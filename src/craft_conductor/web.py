"""The web UI: a small JSON API plus a static single-page app, served from ``craft-conductor run --web``.

Security model: listen on localhost by default; every API call (except login)
needs a session cookie obtained with the password or PIN (see webauth.py); the
cookie is HttpOnly and SameSite=Strict, and state-changing requests must also carry
an ``X-CRAFT-CONDUCTOR`` header, which cross-site pages cannot add without a CORS preflight we
never allow. Requests must name this machine in their Host header, so a web page
can't reach the panel through DNS rebinding. PINs only work for browsers on this
computer.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import hashlib
import hmac
import ipaddress
import base64
import json
import os
import logging
import math
import re
import secrets
import select
import shutil
import socket
import socketserver
import ssl
import tempfile
import threading
import time
import tomllib
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any, Callable

from . import __version__, access, backup, config as configmod, configs, licenses, limits, lock as lockmod, notice, passkeys, pinghelper, safearchive, selfupdate, serverprops, setup as setupmod, stats, webauth
from . import opener, peer, private, servericon, tunnels, uninstall
from . import users as usersmod
from .pagescript import own_script
from .config import ConfigError, ModSpec
from .daemon import STILL_RUNNING, Daemon, set_current_server
from .process import ConsoleStuck, check_command
from .hub import Hub
from .minecraft import Mojang
from .http import HttpError, sha1_file, site_error
from .java import JavaError
from .manager import LeftRunning
from .mods import ModError, ModFile, Unavailable
from .mods.base import safe_file_name
from .mods.curseforge import CurseForgeProvider
from .mods.modrinth import ModrinthProvider, keep_buildable
from .planner import DATAPACK_LOADERS, MOVED, lowest
from .players import PlayerError, Players, broadcast_text
from .properties import number, read_properties, server_name, write_properties
from .removal import rmtree
from .skins import SkinError, Skins

log = logging.getLogger(__name__)

SESSION_COOKIE = "craft_conductor_session"
SESSION_TTL = 7 * 86400
DEVICE_COOKIE = "craft_conductor_device"


def _gone(name: str) -> str:
    """A Set-Cookie that takes cookie ``name`` away."""
    return f"{name}=; Max-Age=0; Path=/; SameSite=Strict"


# Who may do what (the owner, invited people and their phones) is decided in one place: access.py.
MAX_JSON = 1 << 20
MAX_UPLOAD = 512 << 20
MAX_ARCHIVE = 64 << 30
LANGUAGES = ("es", "pt", "fr", "de", "hi", "zh", "vi", "ar", "ko")  # besides English: src/craft_conductor/webui/i18n/<code>.json
UNINSTALL, UNINSTALL_PROGRESS = "/api/hub/uninstall", "/api/hub/uninstall/progress"  # (Uninstall Craft Conductor…)
LOCAL_ONLY = {"/api/open", "/api/hub/open", "/api/hub/remote-install/open", "/api/play-here", "/api/hub/singleplayer/install",
              "/api/hub/firewall/remove", "/api/hub/playit/install", "/api/hub/folders/pick",  # they act on this computer's screen
              UNINSTALL, UNINSTALL_PROGRESS}  # (removing Craft Conductor from this computer: only at it)
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/rich.js": ("rich.js", "text/javascript; charset=utf-8"),
          "/pager.js": ("pager.js", "text/javascript; charset=utf-8"),
          "/manual.md": ("manual.md", "text/markdown; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/craft-conductor-theme.css": ("craft-conductor-theme.css", "text/css; charset=utf-8"),
          "/craft-conductor-modern.css": ("craft-conductor-modern.css", "text/css; charset=utf-8"),
          "/appearance.js": ("appearance.js", "text/javascript; charset=utf-8"),
          "/icon.png": ("icon.png", "image/png"),
          "/icon-192.png": ("icon-192.png", "image/png"),
          "/icon-512.png": ("icon-512.png", "image/png"),
          "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),  # the installed app's notifications
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          "/help-network.svg": ("help-network.svg", "image/svg+xml"),
          "/help-router.svg": ("help-router.svg", "image/svg+xml"),
          "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
          # the page's words in other languages (see i18n.js)
          **{f"/i18n/{code}.json": (f"i18n/{code}.json", "application/json; charset=utf-8") for code in LANGUAGES}}
# The pictures in Help and the user manual (webui/screenshots, retaken by tests/test_screenshots.py).
SCREENSHOTS = sorted(f.name for f in resources.files("craft_conductor").joinpath("webui", "screenshots").iterdir()
                     if f.name.endswith(".png"))
STATIC.update({f"/screenshots/{name}": (f"screenshots/{name}", "image/png") for name in SCREENSHOTS})
# The control panel's scripts besides app.js (app-*.js, loaded by index.html before it): the package's own files.
APP_SCRIPTS = sorted(f.name for f in resources.files("craft_conductor").joinpath("webui").iterdir()
                     if f.name.startswith("app-") and f.name.endswith(".js"))
STATIC.update({f"/{name}": (name, "text/javascript; charset=utf-8") for name in APP_SCRIPTS})
# Roboto, the pages' font, with its license (webui/fonts): in pieces by alphabet, each fetched only by a page
# that shows its letters. The names are the folder's own files, never taken from a request.
FONTS = sorted(f.name for f in resources.files("craft_conductor").joinpath("webui", "fonts").iterdir() if f.name.endswith(".woff2"))
STATIC.update({f"/fonts/{name}": (f"fonts/{name}", "font/woff2") for name in FONTS})
STATIC["/fonts/OFL.txt"] = ("fonts/OFL.txt", "text/plain; charset=utf-8")


SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' https: data:; style-src 'self'; "
                               f"script-src 'self' {own_script('index.html')}; connect-src 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


# Reachable before the first-run notice has been accepted.
# A sign-in with craft-conductor's one-time password (headless first run) can only replace it.
FIRST_SIGN_IN_OK = {"/api/auth/change", "/api/logout", "/api/hub", "/api/notice", "/api/notice/accept", "/api/licenses"}
NOTICE_EXEMPT = {"/api/notice", "/api/notice/accept", "/api/status", "/api/licenses", "/api/auth/change", "/api/hub",
                 UNINSTALL_PROGRESS}  # (the uninstall's progress: its record of the notice may be gone by then)
# What the setup page sends of a server's files, each only once; and for what's added, which one takes it off again.
SENT_ONCE = {"local_mods": "remove_local", "client_local": "remove_client_local", "manual_files": "", "remove_local": "",
             "remove_client_local": ""}
# What the sign-in page asks for, before anyone is signed in.
SIGNING_IN = ("/api/login", "/api/passkey/", "/api/pair", "/api/invite", "/api/auth/reset-")
# Routes whose request body is a file, streamed to disk rather than parsed as JSON.
RAW_UPLOADS = {"/api/hub/stage", "/api/hub/manual/stage", "/api/mods/local", "/api/client/local"}
# Headers a reverse proxy or tunnel adds: a request carrying any of them didn't come straight
# from a browser on this computer.
PROXY_HEADERS = ("X-Forwarded-For", "Forwarded", "X-Real-IP", "X-Forwarded-Host", "X-Forwarded-Proto", "Via",
                 "Tailscale-User-Login", "CF-Connecting-IP", "True-Client-IP")
# The forgotten-password reset's code (in Craft Conductor's own folder: WebUI.new_reset_code).
RESET_FILE = "craft-conductor-reset-code.txt"
SERVER_PATH = re.compile(r"^/api/servers/([a-z0-9][a-z0-9-]{0,63})(/.*)$")


#: What an invited person's player action did, in the activity (#209); {name} is who it was done to.
DID = {"kick": "kicked {name}", "ban": "banned {name}", "pardon": "unbanned {name}", "ban-ip": "banned the IP address of {name}",
       "pardon-ip": "unbanned the IP address {name}", "op": "made {name} an operator", "deop": "took {name}'s operator role away",
       "whitelist-add": "added {name} to the whitelist", "whitelist-remove": "removed {name} from the whitelist",
       "whitelist-on": "turned the whitelist on", "whitelist-off": "turned the whitelist off"}


def _is_mod(mod, mod_id: str, name: str) -> bool:
    """Whether an installed mod whose file is gone is the one the loader misses: it names the mod by the id inside the
    file, which isn't there to be read, so by its name or its file's ("balm": balm-fabric-26.3.0.4.jar)."""
    def plain(x):
        return re.sub(r"[^a-z0-9]", "", x.lower())
    if plain(mod.name) in (plain(mod_id), plain(name)):
        return True
    words = [re.escape(w) for w in re.split(r"[^a-z0-9]+", mod_id.lower()) if w]
    return bool(words) and re.match("[-_. ]?".join(words) + r"[-_. +]*(?:fabric|neoforge|forge|quilt|mc|v?\d)",
                                    mod.filename.lower()) is not None


def did(path: str, body: dict) -> str:
    """An invited person's request in the activity's plain words: "kicked Steve", not "players/action"."""
    def clean(value, n=60):  # (text they typed: one line, short)
        return re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).strip()[:n]
    if path == "/api/players/action" and str(body.get("action")) in DID:
        return DID[str(body.get("action"))].format(name=clean(body.get("name"), 40) or "a player")
    if path == "/api/broadcast":
        return f'broadcast "{clean(body.get("message"), 100)}"'
    return path.removeprefix("/api/")


@functools.lru_cache(maxsize=None)
def static_file(name: str) -> tuple[bytes, str]:
    """The page's own files: read once (they're part of craft-conductor), with an ETag so browsers can
    keep their copy and just ask whether it changed."""
    body = resources.files("craft_conductor").joinpath("webui", name).read_bytes()
    return body, '"' + hashlib.sha256(body).hexdigest()[:20] + '"'


class ApiError(Exception):
    def __init__(self, status: int, message: str, confirm: str = ""):
        super().__init__(message)
        self.status = status
        self.confirm = confirm  # what the page may ask about and send again (e.g. "whitelist-off")


def own_file_name(name: str, refusal: str, *endings: str) -> str:
    """The name a file from someone's computer is kept under; ``refusal``: what's said of another kind of file."""
    from .clientpack import own_name
    if not name.lower().endswith(endings):
        raise ApiError(400, refusal)
    if (kept := own_name(name, *endings)) is None:
        raise ApiError(400, "that file's name can't be used: it's too long, or has a sign that file names can't have. Rename the file first")
    return kept


class SignOutWaits(OSError):
    """Whom `craft-conductor web-password` wants signed out can't be yet (see WebUI.catch_up); in words for anyone."""


class PortBusy(OSError):
    """The control panel couldn't listen on its port: another program has it, or Windows keeps it."""


FALLBACK_PORTS = 30  # ports after the usual one tried when it's taken (WebUI.start's fallback)


def host_allowed(host_header: str | None, extra: list[str]) -> bool:
    """Whether a request's Host header names this machine (guards against DNS rebinding)."""
    if not host_header:
        return True  # HTTP/1.0 clients; browsers always send one
    host = host_header.strip().lower()
    if host.startswith("["):
        host = host[1:host.find("]")] if "]" in host else host
    else:
        host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    host = host.rstrip(".")
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    if host == "localhost" or host.endswith((".localhost", ".local")) or host in extra:
        return True
    name = socket.gethostname().lower()
    return host in (name, name.split(".")[0])


def is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address.split("%")[0]).is_loopback
    except ValueError:
        return False


class WebUI:
    def __init__(self, hub: Hub, host: str | None = None, port: int | None = None):
        self.hub = hub
        cfg = hub.web
        self.host = host or cfg.host
        self.port = cfg.port if port is None else port
        self.store = webauth.AuthStore(hub)   # the hub has the state_dir and [web] settings
        # session token -> (when it ends, whose it is: "owner" or "user:<id>", that person's sign-in epoch)
        self.sessions: dict[str, tuple[float, str, int]] = {}
        self.first_sign_in: set[str] = set()   # sessions that may only choose a password
        self.failures: dict[str, list[float]] = {}
        self.devices = webauth.Devices(hub.state_dir)
        # Cookies named for this control panel's home: browsers don't keep cookies apart by port, so two
        # panels on one computer (both at localhost) signed each other out (#324). The names used before
        # are still read, so nobody is signed out and paired phones stay paired.
        tag = hashlib.sha256(str(Path(hub.state_dir).resolve()).encode()).hexdigest()[:8]
        self.session_cookie, self.device_cookie = f"{SESSION_COOKIE}_{tag}", f"{DEVICE_COOKIE}_{tag}"
        self.passkeys = passkeys.Passkeys(hub.state_dir)
        self.users = usersmod.Users(hub.state_dir)
        try:
            gone = self.devices.drop_unowned()
        except OSError as e:  # (they can't sign in anyway: never a reason the control panel doesn't start)
            log.warning("couldn't read the list of paired phones: %s", e)
            gone = 0
        if gone:
            log.warning("%d paired phone(s) from before phones belonged to a person no longer sign in: "
                        "pair them again for a person (Craft Conductor settings → People)", gone)
        hub.push.audience, hub.push.words = self._may_hear, self._words_for
        hub.push.phones = lambda: self.devices.signed_in(time.time())
        hub.push.catch_up = self.catch_up
        self.lock = threading.Lock()
        self.catch_up_lock = threading.Lock()
        self.caught_up: dict[str, str] | None = None   # AuthStore.sign_outs() as they were when last done (None: not looked yet)
        self.waits_for = ""   # why that can't be done just now (logged once)
        self.network_lock = threading.Lock()
        self.httpd: ThreadingHTTPServer | None = None
        self.handler_class = None
        self.doors = tunnels.Doors(self)   # Tailscale's and Cloudflare's own ways in (tunnels.py)
        self.reset_code: tuple[str, float] | None = None   # (the code in RESET_FILE, until when it works)
        self._apis: dict[str, Api] = {}
        self.hub_api = HubApi(self)
        try:
            self.catch_up()
        except SignOutWaits:
            pass  # (the control panel opens; it's tried again before anything is answered)

    @property
    def auth(self) -> webauth.Auth:
        return self.store.get()

    def risk(self, name: str) -> bool:
        """Whether this safety rule was switched off ([web] accept_risks, or Craft Conductor settings → Advanced)."""
        return name in self.hub.web.accept_risks

    def remote_ok(self) -> bool:
        """Sign-ins from other devices and tunnels may be allowed: a strong password, or the owner chose
        to allow a weaker one (never the default PASSWORD, nor a one-time password)."""
        a = self.auth
        return a.remote_ready or (self.risk("weak-remote-password") and not a.default and not a.temporary)

    def api_for(self, sid: str) -> Api:
        d = self.hub.get(sid)
        if d is None:
            raise ApiError(404, "there's no server with that id (it may have been removed)")
        api = self._apis.get(sid)
        if api is None or api.d is not d:
            api = self._apis[sid] = Api(self, d, sid)
        return api

    @property
    def api(self) -> Api:
        """The server's API when there is only one (`craft-conductor run`)."""
        only = self.hub.only()
        if not only:
            raise ApiError(404, "pick a server first")
        return self.api_for(only[0])

    @property
    def tls(self) -> bool:
        """HTTPS, with a certificate the user provides (encrypts sign-ins over a network)."""
        cfg = self.hub.web
        return bool(cfg.tls_cert and cfg.tls_key and Path(cfg.tls_cert).is_file() and Path(cfg.tls_key).is_file())

    @property
    def url(self) -> str:
        host = "localhost" if self.host in ("127.0.0.1", "0.0.0.0", "::") else self.host
        return f"{'https' if self.tls else 'http'}://{host}:{self.httpd.server_address[1] if self.httpd else self.port}/"

    def start(self, fallback: bool = False) -> None:
        """Listen on the control panel's port. With ``fallback`` (the usual port, not one chosen by
        hand) a port that's taken is no dead end: the next free one is used this time, and said so."""
        ui = self

        class Handler(RequestHandler):
            web = ui
        self.handler_class = Handler
        try:
            self.httpd = _Server((self.host, self.port), Handler)
        except OSError as e:
            self.httpd = self._another_port(Handler, e) if fallback else None
            if self.httpd is None:
                raise PortBusy(f"Craft Conductor's control panel couldn't use port {self.port}: another program on this "
                               f"computer is using it, or Windows keeps that port for itself ({e.strerror or e}). Close "
                               f"the other program, or start Craft Conductor on another port: craft-conductor start "
                               f"--web-port {self.port + 5}") from e
        self.httpd.daemon_threads = True
        if self.tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            try:
                context.load_cert_chain(self.hub.web.tls_cert, self.hub.web.tls_key)
                self.httpd.tls_context = context
                self.httpd.plain_http_reply = NOT_HTTPS
            except (OSError, ssl.SSLError) as e:
                log.error("couldn't use the HTTPS certificate (%s); the control panel stays on plain HTTP", e)
                self.hub.web.tls_cert = ""
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="web").start()
        log.info("web UI at %s - password: %s", self.url, webauth.describe(self.auth))
        if not self.hub.is_single:
            threading.Thread(target=self._resume_tunnels, daemon=True, name="tunnels").start()

    def _resume_tunnels(self) -> None:
        """Tailscale's way in, as it was set up (and moved there from the usual port, from before); a
        Cloudflare tunnel left running when Craft Conductor closed suddenly is stopped."""
        from . import tailscale
        try:
            self.doors.leftover()
            if tailscale.exe() is not None or self.doors.saved_tailscale():
                self.doors.resume(tailscale.status, lambda port, funnel: tailscale.serve(port, funnel))
        except Exception as e:  # (never a reason the control panel doesn't start)
            log.warning("couldn't set up the Tailscale address again: %s", e)

    def _another_port(self, handler, error: OSError):
        """A listener on the next free port after the usual one, leaving out the ones Craft Conductor
        uses for other things (friends' downloads, the SSH tunnel to a rented server); None if
        there's none."""
        from .remoteinstall import LOCAL_PORT
        skip = {LOCAL_PORT, *self.hub.reserved_ports()}
        for port in range(self.port + 1, min(self.port + 1 + FALLBACK_PORTS, 65536)):
            if port in skip:
                continue
            try:
                server = _Server((self.host, port), handler)
            except OSError:
                continue
            log.warning("port %s is taken (%s), so the control panel is on port %s this time", self.port,
                        error.strerror or error, port)
            return server
        return None

    def stop(self) -> None:
        self.doors.close_all()
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()

    def apply_network(self) -> None:
        """Rebind only the listener; keep sessions, setup jobs and Minecraft alive."""
        with self.network_lock:
            target = self.hub.web.host
            if target == self.host:
                return
            if target not in ("127.0.0.1", "localhost", "::1") and not self.remote_ok():
                raise ApiError(400, "first set a strong password before allowing other devices")
            old = self.httpd
            if old is None:
                raise ApiError(409, "the control panel isn't listening yet")
            port = old.server_address[1]
            old.shutdown()
            old.server_close()
            try:
                replacement = _Server((target, port), old.RequestHandlerClass)
            except OSError as e:
                # Keep the local panel usable and let the owner retry.
                replacement = _Server((self.host, port), old.RequestHandlerClass)
                error = e
            else:
                self.host = target
                error = None
            replacement.daemon_threads = True
            replacement.tls_context = old.tls_context
            replacement.plain_http_reply = old.plain_http_reply
            self.httpd = replacement
            threading.Thread(target=replacement.serve_forever, daemon=True, name="web").start()
            if error:
                raise ApiError(409, "couldn't apply remote access; the previous connection was restored. Try again.") from error

    # ------------------------------------------------------------ sessions
    def _attempt(self, keys: list[str], now: float) -> None:
        """Five tries per five minutes, for each of ``keys`` (the address, and the username tried);
        counted before the check, not after: tries sent all at once can't slip past the limit.
        None when the owner switched the limit off ([web] accept_risks "no-sign-in-limit")."""
        if self.risk("no-sign-in-limit"):
            return
        with self.lock:
            if len(self.failures) > 1000:  # forget old attempts, so the table can't grow without end
                self.failures = {k: v for k, v in self.failures.items() if v and now - v[-1] < 300}
            for key in keys:
                if len([t for t in self.failures.get(key, []) if now - t < 300]) >= 5:
                    raise ApiError(429, "too many attempts; wait a few minutes")
            for key in keys:
                self.failures[key] = [t for t in self.failures.get(key, []) if now - t < 300] + [now]

    def login(self, password: str, client: str, local: bool = True, username: str = "") -> str:
        if username:
            return self.user_login(username, password, client)
        now = time.time()
        auth = self.auth
        if not local and not self.remote_ok() and not auth.temporary:
            raise ApiError(403, "signing in from another device needs a strong password "
                                f"({webauth.STRONG_RULES}); set one in Craft Conductor settings on the server's own computer")
        self._attempt([client], now)
        if not auth.check(password):
            raise ApiError(401, "wrong PIN" if auth.mode == "pin" else "wrong password")
        with self.lock:
            self.failures.pop(client, None)
            token = self._new_session(now)
            if auth.temporary:
                self.first_sign_in.add(token)
            return token

    def user_login(self, username: str, password: str, client: str) -> str:
        """An invited person signing in (their password is always a strong one: users.accept)."""
        now = time.time()
        name = str(username).strip().lower()[:40]
        self._attempt([client, "user:" + name], now)
        u = self.users.check(name, password)
        if u is None:
            raise ApiError(401, "wrong username or password")
        log.info("%s signed in (from %s)", u.get("name") or u["username"], client)
        with self.lock:
            self.failures.pop(client, None)
            self.failures.pop("user:" + name, None)
            return self._new_session(now, f"user:{u['id']}", u.get("epoch", 0))

    def passkey_login(self, rp_id: str, origins: set[str], b: dict, client: str, local: bool) -> str:
        """Sign in with a fingerprint or face (passkeys.py): the same limits as a password."""
        now = time.time()
        self._attempt([client], now)
        try:
            used = self.passkeys.verify(rp_id, origins, str(b.get("id", "")), str(b.get("client_data", "")),
                                        str(b.get("auth_data", "")), str(b.get("signature", "")))
        except (passkeys.PasskeyError, ValueError) as e:
            raise ApiError(401, str(e)) from None
        who = used.get("owner", "owner")
        if who == "owner":
            if not local and not self.remote_ok():
                raise ApiError(403, "signing in from another device needs a strong password set first")
            epoch = 0
        else:
            u = self.users.get(who.removeprefix("user:"))
            if u is None or not u.get("password"):
                raise ApiError(401, "that passkey's person was removed, or has a new sign-in link to use first")
            epoch = u.get("epoch", 0)
        log.info("signed in with the passkey %s", used["name"])
        with self.lock:
            self.failures.pop(client, None)
            return self._new_session(now, who, epoch)

    def accept_invite(self, token: str, username: str, password: str, client: str) -> str:
        """Someone opened their invite link and chose a username and password: they're signed in."""
        now = time.time()
        self._attempt(["invite:" + client], now)
        try:
            u = self.users.accept(token, username, password, now)
        except usersmod.UserError as e:
            raise ApiError(400, str(e)) from None
        log.info("%s used their invite link and chose the username %s", u.get("name"), u["username"])
        with self.lock:
            self.failures.pop("invite:" + client, None)
            return self._new_session(now, f"user:{u['id']}", u.get("epoch", 0))

    def _new_session(self, now: float, who: str = "owner", epoch: int = 0) -> str:
        token = secrets.token_urlsafe(32)
        self.sessions = {t: s for t, s in self.sessions.items() if s[0] > now}
        self.sessions[token] = (now + SESSION_TTL, who, epoch)
        return token

    def subject(self, token: str | None, device_token: str | None, client: str) -> access.Subject | None:
        """Who sent this request, from their session (or paired phone) and the people's current grants;
        None for nobody signed in (or someone removed, or whose password was replaced, just now)."""
        now = time.time()
        if token:
            with self.lock:
                s = self.sessions.get(token)
            if s is not None and s[0] > now:
                if s[1] == "owner":
                    return access.OWNER_SUBJECT
                found = self.users.subject(s[1].removeprefix("user:"), s[2])
                if found is not None:
                    return found
                with self.lock:
                    self.sessions.pop(token, None)
        device = self.devices.find(device_token, now)
        if device is not None:
            found = self.users.subject(device["user_id"], device=device["id"])
            if found is not None:
                self.devices.seen(device["id"], client, now)
                return dataclasses.replace(found, device_name=device.get("name", ""))
        return None

    def _may_hear(self, who: str, sid: str) -> bool:
        """For phone notifications: whether this person may hear about this server now."""
        found = self.users.subject(who.removeprefix("user:")) if who.startswith("user:") else None
        return found is not None and found.can(sid, "status.view")

    def _words_for(self, who: str, sid: str, message: str) -> str | None:
        """For phone notifications: what this person reads of a server's message (None: nothing)."""
        found, d = self.users.subject(who.removeprefix("user:")), self.hub.get(sid)
        if found is None or d is None:
            return None
        return access.message_answer(found, sid, message, roots=(d.m.config.root, d.m.server_dir))

    def sign_out_person(self, user_id: str) -> None:
        """Someone was removed, or given a new sign-in link: their sessions, phones, passkeys and
        notifications end now."""
        key = f"user:{user_id}"
        with self.lock:
            self.sessions = {t: s for t, s in self.sessions.items() if s[1] != key}
        self.devices.remove(user_id=user_id)
        self.passkeys.remove(None, owner=key)
        self.hub.push.unsubscribe(who=key)

    def change(self, mode: str, secret: str, local: bool) -> str:
        # Serialize password changes with rebinding and saving network access:
        # a concurrent switch must never open a listener after accepting a PIN.
        with self.network_lock:
            return self._change(mode, secret, local)

    def _change(self, mode: str, secret: str, local: bool) -> str:
        """Change how the panel is protected; signs the owner out everywhere else (their passkeys
        and notifications go too) and returns a new session. Invited people keep their own sign-ins."""
        if self.remote_on() and not (mode == "password" and webauth.strong_password(secret)) \
                and not self.risk("weak-remote-password"):
            raise ApiError(400, "remote access is on, so the password must be strong: " + webauth.STRONG_RULES
                           + ". PINs can't be used then")
        if self.auth.temporary and not local and not (mode == "password" and webauth.strong_password(secret)):
            raise ApiError(400, "choose a strong password: " + webauth.STRONG_RULES)
        self.store.set(mode, secret)
        self._sign_out_owner()  # (the browser it was changed in turns its own notifications on again)
        log.info("web UI sign-in changed to %s", mode)
        with self.lock:
            return self._new_session(time.time())

    def _sign_out_owner(self) -> None:
        """The owner's password changed: their sessions, passkeys and notifications end."""
        if self.passkeys.remove(None, owner="owner"):
            log.info("removed the fingerprint and face sign-ins because the password changed")
        with self.lock:
            self.sessions = {t: s for t, s in self.sessions.items() if s[1] != "owner"}
            self.first_sign_in.clear()
        self.hub.push.unsubscribe(who="owner")

    def remote_on(self) -> bool:
        """Other devices can reach the panel (network access is on)."""
        return any(host not in ("127.0.0.1", "localhost", "::1") for host in (self.hub.web.host, self.host))

    RESET_MINUTES = 10

    def reset_file(self) -> Path:
        """Where the code to reset the password is written: Craft Conductor's own folder, which only
        someone at this computer (or signed in to it) can open."""
        return (self.hub._single.m.config.root if self.hub.is_single else self.hub.home) / RESET_FILE

    def new_reset_code(self, now: float | None = None) -> Path:
        """A new code for the forgotten-password reset, in RESET_FILE (the last one stops working)."""
        now = time.time() if now is None else now
        code = "-".join("".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4)) for _ in range(2))
        path = self.reset_file()
        private.write_text(path, f"Craft Conductor: the code to reset its password is\n\n    {code}\n\n"
                                 f"Type it on the sign-in page. It works once, for {self.RESET_MINUTES} minutes "
                                 f"(made {time.strftime('%Y-%m-%d %H:%M', time.localtime(now))}).\n"
                                 "Didn't ask for it? Delete this file; nothing has changed.\n")
        with self.lock:
            self.reset_code = (code, now + self.RESET_MINUTES * 60)
        log.info("a code to reset the password was written to %s", path)
        return path

    def use_reset_code(self, typed: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._attempt(["reset-code"], now)
        typed = re.sub(r"[\s-]", "", str(typed)).upper()
        with self.lock:
            code = self.reset_code
            ok = bool(code and now < code[1] and typed and hmac.compare_digest(typed, code[0].replace("-", "")))
            if ok:
                self.reset_code = None
        if not ok:
            raise ApiError(401, "that isn't the code in the file, or it expired: make a new one")
        try:
            self.reset_file().unlink(missing_ok=True)
        except OSError:
            pass

    def reset_to_default(self) -> None:
        """A forgotten password, from the server's own computer: back to the default, and everyone
        is signed out (paired phones too); invite links and pairing codes not used yet stop
        working. Invited people keep their accounts and can sign in again."""
        self.store.reset()
        self._sign_out_everyone()
        log.info("web UI password reset to the default from this computer")

    def _sign_out_everyone(self) -> None:
        self.devices.remove(None)
        self.passkeys.remove(None, owner="owner")
        self.users.cancel_all_links()
        with self.lock:
            self.sessions.clear()
            self.failures.clear()
        self.hub.push.everyone_signed_out()

    def catch_up(self) -> None:
        """`craft-conductor web-password` changed the password, just now or while Craft Conductor was closed: sign out
        whom the page's own reset or change would have. Before any request is answered or notification sent; each once,
        so whoever signs in afterwards stays signed in. SignOutWaits: it couldn't be done yet, so nobody gets in; the
        next request or notification tries again."""
        try:
            if self.store.sign_outs() != self.caught_up:
                self._catch_up()
        except Exception as e:
            if self.waits_for != str(e):
                self.waits_for = str(e)
                log.warning("couldn't sign out whom craft-conductor web-password asked for; trying again at the next request: %s", e)
            raise SignOutWaits("Signing out isn't finished yet: Craft Conductor can't open or save one of its files. On the "
                               "server's computer, close other programs and make sure its disk isn't full. It then goes on "
                               "by itself: try again in a moment.") from e

    def _catch_up(self) -> None:
        with self.catch_up_lock:
            asked = self.store.sign_outs()
            if asked == self.caught_up:
                return
            done = self.store.signed_out()
            new = [who for who, mark in asked.items() if done.get(who) != mark]
            if new:
                if "everyone" in new:
                    self._sign_out_everyone()
                else:
                    self._sign_out_owner()
                try:
                    self.store.save_signed_out(asked)
                except OSError as e:  # (it's done; at worst it's done once more at the next start)
                    log.warning("couldn't note that people were signed out, so they may be once more at the next start: %s", e)
                log.info("signed out %s: the password was changed with craft-conductor web-password",
                         "everyone" if "everyone" in new else "the owner")
            self.caught_up, self.waits_for = asked, ""

    def phone_of(self, subject: access.Subject, device_token: str | None) -> str:
        """The paired phone (its id) this person's browser is, also when they signed in there with their password too;
        "" when it's none."""
        if subject.device or subject.is_owner:
            return subject.device
        device = self.devices.find(device_token, time.time())
        return device["id"] if device and device["user_id"] == subject.user_id else ""

    def logout(self, token: str | None) -> None:
        with self.lock:
            self.sessions.pop(token or "", None)


HANDSHAKE_SECONDS = 15


def close_gently(sock) -> None:
    """Finish sending, then read what the client sent (unread): closing with unread data makes
    macOS and Windows reset the connection, which can lose the answer before it's read."""
    try:
        sock.shutdown(socket.SHUT_WR)
        sock.settimeout(2)
        received = 0
        while received < 65536:
            chunk = sock.recv(4096)
            if not chunk:
                break
            received += len(chunk)
    except OSError:
        pass


class _Server(ThreadingHTTPServer):
    """One thread per connection, with a cap: connections past MAX_CONNECTIONS are closed at
    once, so a flood of idle connections can't use up threads and memory. (Each handler also
    times out a connection that goes quiet; see REQUEST_TIMEOUT.)"""
    daemon_threads = True
    MAX_CONNECTIONS = 64
    MAX_PER_ADDRESS = 32  # of them, for one address: the others stay free for everyone else (not for this computer:
    #                       a tunnel's visitors all come from it)
    request_queue_size = 64  # (connections waiting to be accepted: a page opening fires off many at once)
    # On Windows, SO_REUSEADDR (http.server sets it) lets a second program listen on a port that's in
    # use: two Craft Conductors then shared the friends' download port, and invites reached the wrong
    # one. Without it the second gets "port in use", which the callers already handle. (Elsewhere it
    # only lets a port be used again straight after a restart, so it stays.)
    allow_reuse_address = os.name != "nt"

    def __init__(self, *args, **kwargs):
        self._slots = threading.BoundedSemaphore(self.MAX_CONNECTIONS)
        self._handlers: set = set()  # (the connections open now: see server_close)
        self._handlers_lock = threading.Lock()
        self._per_address: dict[str, int] = {}
        self.closing = False
        super().__init__(*args, **kwargs)

    def opened(self, handler) -> None:
        with self._handlers_lock:
            self._handlers.add(handler)

    def finished(self, handler) -> None:
        with self._handlers_lock:
            self._handlers.discard(handler)

    def server_close(self):
        """Stop listening, and end the connections kept open for a next request with it: once network access is
        switched off (or a tunnel's way in closed), a phone mustn't go on through a connection it already had.
        One answering a request now finishes that answer, then closes."""
        self.closing = True
        super().server_close()
        with self._handlers_lock:
            handlers = list(self._handlers)
        for handler in handlers:
            if handler.waiting:
                self._end(handler)

    @staticmethod
    def _end(handler) -> None:
        try:  # (the plain socket's shutdown, also under TLS: it wakes the read waiting on it)
            socket.socket.shutdown(handler.connection, socket.SHUT_RDWR)
        except OSError:
            pass

    def _free_one(self, address: str | None = None) -> bool:
        """Every place taken: a connection only kept open for a next request gives its place to a new one (the
        browser that had it opens another when it needs one). False when every connection is answering. With ``address``: only one of its own."""
        with self._handlers_lock:
            idle = next((h for h in self._handlers if h.waiting and address in (None, h.client_address[0])), None)
        if idle is None:
            return False
        idle.waiting = False  # (not picked twice)
        self._end(idle)
        return True

    def _count(self, address: str, change: int) -> bool:
        """One connection more or less from an address; False when it has as many as it may have."""
        if is_loopback(address):
            return True
        with self._handlers_lock:
            n = self._per_address.get(address, 0) + change
            if n > self.MAX_PER_ADDRESS:
                return False
            if n > 0:
                self._per_address[address] = n
            else:
                self._per_address.pop(address, None)
            return True

    def _admit(self, address: str) -> bool:
        if self._count(address, 1):
            return True
        if not self._free_one(address):  # (one of its own that's only kept open gives its place, as below)
            return False
        until = time.monotonic() + 2
        while time.monotonic() < until:
            if self._count(address, 1):
                return True
            time.sleep(0.02)
        return False

    def process_request(self, request, client_address):
        if not self._admit(client_address[0]):
            self.shutdown_request(request)
            return
        if not self._slots.acquire(blocking=False) and not (self._free_one() and self._slots.acquire(timeout=2)):
            self._count(client_address[0], -1)
            self.shutdown_request(request)  # too busy: drop it rather than queue it
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._count(client_address[0], -1)
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._count(client_address[0], -1)
            self._slots.release()

    # HTTPS: the handshake happens in finish_request, in the connection's own thread, so a slow
    # or silent client can't hold up anyone else (wrapping the listening socket would do it in
    # the one thread that accepts every connection).
    tls_context: ssl.SSLContext | None = None
    plain_http_reply = b""   # for a browser talking plain HTTP to the HTTPS port

    def finish_request(self, request, client_address):
        if self.tls_context is None:
            return super().finish_request(request, client_address)
        request.settimeout(HANDSHAKE_SECONDS)
        try:
            first = request.recv(1, socket.MSG_PEEK)
            if first != b"\x16":  # not a TLS handshake
                if first:
                    request.sendall(self.plain_http_reply)
                    close_gently(request)
                return
            tls = self.tls_context.wrap_socket(request, server_side=True)
        except (OSError, ssl.SSLError) as e:
            log.debug("connection from %s dropped: %s", client_address[0], e)
            return
        try:
            tls.settimeout(self.RequestHandlerClass.timeout)
            self.RequestHandlerClass(tls, client_address, self)
        finally:
            try:
                tls.close()
            except OSError:
                pass

    def server_bind(self):
        # HTTPServer.server_bind() looks up the host's full DNS name, which can take
        # many seconds on macOS. The name isn't needed, so skip the lookup.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


NOT_HTTPS = (b"HTTP/1.1 400 Bad Request\r\nContent-Type: text/plain; charset=utf-8\r\nConnection: close\r\n\r\n"
             b"This is Craft Conductor's control panel, on HTTPS: open it with https:// at the start of the address.\n")
REQUEST_TIMEOUT = 60  # seconds a connection may sit silent before it's closed
KEEP_ALIVE_SECONDS = 15  # how long a connection kept open waits for the browser's next request
# (while it waits, it looks this often whether it's to end: a closed socket doesn't wake a read on Windows)
KEEP_ALIVE_CHECK = 0.5


class RequestHandler(BaseHTTPRequestHandler):
    web: WebUI
    server_version = f"craft-conductor/{__version__}"
    timeout = REQUEST_TIMEOUT
    # Connections are kept open for the browser's next request (HTTP/1.1). With one connection per request a
    # page's 30-odd files, and its status every two seconds, each took a new one, and a busy computer could run
    # out of them: a script or stylesheet then didn't load, and the page broke (#460). Over remote access each
    # request also had a whole new HTTPS handshake.
    protocol_version = "HTTP/1.1"
    _body_read = False  # whether this request's body was read (see _fail)
    _body_done = False  # whether all of it was read (else the connection closes after the answer: see end_headers)
    _status = 0
    _said_length = False
    waiting = False  # waiting for the next request on a connection kept open (see _Server.server_close)

    def log_message(self, fmt, *args):  # keep the server console clean
        log.debug("web: " + fmt, *args)

    # --------------------------------------------------------------- connections kept open
    def setup(self):
        super().setup()
        opened = getattr(self.server, "opened", None)
        if opened is not None:
            opened(self)

    def finish(self):
        try:
            super().finish()
        finally:
            finished = getattr(self.server, "finished", None)
            if finished is not None:
                finished(self)

    def handle(self):
        self.close_connection = True
        try:
            self.handle_one_request()
            while not self.close_connection and self._next_request():
                self.handle_one_request()
        except (OSError, ValueError) as e:  # (the connection ended under it: the browser left, or the listener closed)
            log.debug("web: connection from %s ended: %s", self.client_address[0], e)
            self.close_connection = True

    def _next_request(self) -> bool:
        """Wait for the browser's next request on this connection, up to KEEP_ALIVE_SECONDS: False when none came,
        or the connection is to end (its listener closed, or its place given to a new connection)."""
        self.waiting = True
        end = time.monotonic() + KEEP_ALIVE_SECONDS
        pending = getattr(self.connection, "pending", None)  # (HTTPS: what's already decrypted, waiting here)
        while self.waiting and not getattr(self.server, "closing", False):
            if pending is not None and pending():
                return True
            left = end - time.monotonic()
            if left <= 0:
                return False
            if select.select([self.connection], [], [], min(KEEP_ALIVE_CHECK, left))[0]:
                return True
        return False

    def parse_request(self) -> bool:
        # (a request came: the usual time for the rest of it, and nothing of the last one carried over)
        self.waiting = False
        self._body_read = self._body_done = False
        self.connection.settimeout(self.timeout)
        if getattr(self.server, "closing", False):
            # A request on a connection kept open by a listener that's closed now (network access switched off, a
            # tunnel's way in closed): not answered. A browser sends it again on a new connection, which the
            # listener open now answers, or not.
            self.close_connection = True
            return False
        return super().parse_request()

    def send_response_only(self, code, message=None):
        self._status, self._said_length = code, False
        super().send_response_only(code, message)

    def send_header(self, keyword, value):
        if keyword.lower() == "content-length":
            self._said_length = True
        super().send_header(keyword, value)

    def end_headers(self):
        # Kept open only when the answer says where it ends, and the request's body was all read: what's left of
        # either would be taken for the next answer or request.
        if not self.close_connection and self._status >= 200 and not (
                (self._said_length or self._status in (204, 304)) and self._body_complete()):
            self.send_header("Connection", "close")
        super().end_headers()

    def _body_complete(self) -> bool:
        # (a body sent in chunks, or with two lengths, isn't read here: where it ends is left unsure)
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length") or []) > 1:
            return False
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return False
        return length == 0 or self._body_done

    # --------------------------------------------------------------- utils
    def _send(self, status: int, body: bytes, content_type: str, headers: dict[str, str] | None = None):
        self._drain()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        headers = {"Cache-Control": "no-store", **SECURITY_HEADERS, **(headers or {})}
        if self.web.tls:
            headers["Strict-Transport-Security"] = "max-age=31536000"
        for k, v in headers.items():
            for one in (v if isinstance(v, list) else [v]):  # (two Set-Cookie headers: a list)
                self.send_header(k, one)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path):
        """Stream a file from disk as a download."""
        size = path.stat().st_size
        self._drain()
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(size))
        quoted = urllib.parse.quote(path.name)
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quoted}")
        for k, v in {"Cache-Control": "no-store", **SECURITY_HEADERS}.items():
            self.send_header(k, v)
        self.end_headers()
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def _json(self, status: int, obj: Any, headers: dict[str, str] | None = None):
        self._send(status, json.dumps(obj).encode(), "application/json", headers)

    def _token(self) -> str | None:
        return self._cookie_value(self.web.session_cookie) or self._cookie_value(SESSION_COOKIE)

    def _device_token(self) -> str | None:
        return self._cookie_value(self.web.device_cookie) or self._cookie_value(DEVICE_COOKIE)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "bad Content-Length") from None
        if length > MAX_JSON:
            raise ApiError(413, "request too large")
        if length < 0:  # (reading -1 bytes would read until the client stops sending)
            raise ApiError(400, "bad Content-Length")
        self._body_read = True
        raw = self.rfile.read(length) if length else b"{}"
        self._body_done = not length or len(raw) == length
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise ApiError(400, "invalid JSON") from None
        if not isinstance(data, dict):
            raise ApiError(400, "expected a JSON object")
        return data

    def _cookie(self, token: str, device: bool = False, ttl: int = SESSION_TTL) -> list[str]:
        """This panel's cookie, and the one of the name every panel used before taken away (#324)."""
        secure = "; Secure" if self.web.tls or self._door() else ""  # (a tunnel's address is HTTPS)
        name, old = (self.web.device_cookie, DEVICE_COOKIE) if device else (self.web.session_cookie, SESSION_COOKIE)
        return [f"{name}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={ttl}{secure}", _gone(old)]

    def _cookie_value(self, name: str) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        return cookie[name].value if name in cookie else None

    def _pair(self):
        """A phone that scanned the pairing QR code: swap the one-time code for its own key."""
        now = time.time()
        client = self._visitor()
        if not self.web.remote_ok():
            raise ApiError(403, "set a strong password on the server's computer before pairing a phone")
        with self.web.lock:
            recent = [t for t in self.web.failures.get("pair:" + client, []) if now - t < 300]
            if len(recent) >= 5 and not self.web.risk("no-sign-in-limit"):
                raise ApiError(429, "too many attempts; wait a few minutes")
            self.web.failures["pair:" + client] = recent + [now]  # (forgotten again if it works)
        b = self._body()
        try:
            token, device = self.web.devices.pair(str(b.get("code", "")), str(b.get("name", "")), client, now)
        except ConfigError as e:
            raise ApiError(400, str(e)) from None
        with self.web.lock:
            self.web.failures.pop("pair:" + client, None)
        person = self.web.users.get(device["user_id"]) or {}
        log.info("paired %s for %s (from %s)", device["name"], person.get("name", "?"), client)
        return self._json(200, {"ok": True, "name": device["name"]},
                          {"Set-Cookie": self._cookie(token, device=True, ttl=webauth.DEVICE_DAYS * 86400)})

    def _refuse(self, subject, method: str, path: str, sid: str = "") -> None:
        log.info("refused %s %s%s for %s%s", method, path, f" on {sid}" if sid else "", subject.name,
                 f" (phone {subject.device_name})" if subject.device else "")

    def _local(self) -> bool:
        """A browser on this computer, talking to us directly (not through a proxy), by what the
        request says; _here() also checks which program sent it.

        "Local" unlocks the PIN and no-password modes and the forgotten-password reset, so
        anything that looks like a proxy on this computer (nginx, Caddy, `tailscale serve`,
        a tunnel) counts as remote, and so does a Host that isn't this computer's loopback name,
        and anything through a tunnel's own way in (tunnels.py)."""
        if self._door() or not is_loopback(self.client_address[0]) or any(self.headers.get(h) for h in PROXY_HEADERS):
            return False
        host = (self.headers.get("Host") or "localhost").strip().lower()
        host = host[1:host.find("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
        return host in ("localhost", "127.0.0.1", "::1")

    def _door(self) -> str | None:
        """Which tunnel's way in this request came through ("tailscale", "cloudflare"), or None."""
        return getattr(self.server, "tunnel", None)

    def _here(self) -> bool:
        """On this computer (see _local), and the connection's program is one of this account's,
        not a tunnel's (peer.py: playit.gg's tunnels, for one, add no header to tell). Worked out
        once for each connection."""
        if not self._local():
            return False
        if getattr(self, "_here_for", None) != self.client_address:
            self._here_for = self.client_address
            self._here_was = peer.a_person_here(self.client_address, self.server.server_address[1])
        return self._here_was

    def _visitor(self) -> str:
        """Whose sign-in tries these are, and the address said in the activity: at a tunnel's way in,
        what that tunnel says about the visitor; on this computer, "this computer" (never shared
        with a tunnel that adds no header); otherwise the address the connection came from."""
        door = self._door()
        if door:
            return tunnels.visitor_key(door, self.headers)
        if is_loopback(self.client_address[0]):
            return "this computer" if self._here() else "passed on from this computer"
        return self.client_address[0]

    def _rp(self) -> tuple[str, set[str]]:
        """The passkey "relying party": this address's host name, and the page origins that may
        use it (passkeys.py). Browsers only allow them on HTTPS or localhost, never an IP address."""
        raw = (self.headers.get("Host") or "").strip().lower()
        host = raw[1:raw.find("]")] if raw.startswith("[") and "]" in raw else raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw
        try:
            ipaddress.ip_address(host)
            raise ApiError(400, "fingerprint and face sign-in needs a host name (like the Tailscale address), not an IP address")
        except ValueError:
            pass
        if not re.fullmatch(r"[a-z0-9.-]{1,253}", host):
            raise ApiError(400, "that address can't use fingerprint or face sign-in")
        origins = {f"https://{raw}"}
        if host == "localhost" or host.endswith(".localhost"):
            origins.add(f"http://{raw}")
        return host, origins

    def _host_ok(self) -> bool:
        door = self._door()
        if door:  # (a tunnel's way in answers only for that tunnel's own address)
            if self.web.doors.host_ok(door, self.headers.get("Host")):
                return True
            self._send(421, b"This address isn't this tunnel's.\n", "text/plain; charset=utf-8")
            return False
        if host_allowed(self.headers.get("Host"), self.web.hub.web.allowed_hosts):
            return True
        self._send(421, b"This address isn't allowed. If you reach craft-conductor through a reverse proxy or a custom "
                        b"host name, add it to [web] allowed_hosts in craft-conductor.toml.\n", "text/plain; charset=utf-8")
        return False

    # ------------------------------------------------------------ routing
    def do_GET(self):
        if not self._host_ok():
            return
        path, _, qs = self.path.partition("?")
        if path in STATIC:
            name, ctype = STATIC[path]
            body, etag = static_file(name)
            if self.headers.get("If-None-Match") == etag:  # the browser's copy is current
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return None
            return self._send(200, body, ctype, {"ETag": etag, "Cache-Control": "no-cache"})
        self._dispatch("GET", path, urllib.parse.parse_qs(qs))

    def do_POST(self):
        self._body_read = False  # (the same handler answers each request on a kept-open connection)
        if not self._host_ok():
            return
        path, _, qs = self.path.partition("?")
        self._dispatch("POST", path, urllib.parse.parse_qs(qs))

    def _last_update(self) -> dict | None:
        """How the last update ended (public: only whether it worked and between which versions): the page
        that asked for it asks this when the restart has signed everyone out."""
        r = self.web.hub.update_result()
        return {k: r.get(k) for k in ("ok", "reverted", "from", "to", "at")} if r else None

    def _dispatch(self, method: str, path: str, query: dict[str, list[str]]):
        said = str  # (an error's text, as whoever asked may see it)
        set_current_server(None)  # (a kept-open connection's last request mustn't put this one in that server's activity)
        try:
            if not path.startswith("/api/"):
                raise ApiError(404, "not found")
            if method == "POST" and self.headers.get("X-CRAFT-CONDUCTOR") != "1":
                raise ApiError(403, "missing X-CRAFT-CONDUCTOR header")
            if getattr(self.web.hub, "uninstalling", False) and path != UNINSTALL_PROGRESS:
                # (Craft Conductor is being removed: nothing answers that might write its files again)
                raise ApiError(503, "Craft Conductor is being removed from this computer")
            if path != UNINSTALL_PROGRESS:
                try:
                    self.web.catch_up()
                except SignOutWaits as e:  # (nobody is signed in: the sign-in page opens, and says it when it's used)
                    if (method, path) != ("GET", "/api/auth"):
                        raise ApiError(503 if path.startswith(SIGNING_IN) else 401, str(e)) from None
            local = self._here()
            visitor = self._visitor()
            if path == "/api/auth" and method == "GET":
                info = self.web.auth.info()
                try:
                    info = {**info, "passkeys": self.web.passkeys.count(self._rp()[0]) > 0}
                except (ApiError, OSError):
                    info = {**info, "passkeys": False}
                # (the sign-in dialog lists what a new password needs: a strong one with remote
                # access on, or when replacing a one-time password from another device)
                expected = (query.get("expected") or [""])[-1]
                return self._json(200, {**info, "local": local, "version": __version__,
                                        "reset_code": not self.web.risk("reset-without-code"),
                                        "matches": selfupdate.same_version(expected, __version__),
                                        "last_update": self._last_update(),
                                        "strong_required": self.web.remote_on() or (bool(info.get("temporary")) and not local)})
            if path == "/api/login" and method == "POST":
                b = self._body()
                token = self.web.login(str(b.get("password", "")), visitor, local,
                                       username=str(b.get("username") or "").strip())
                return self._json(200, {"ok": True}, {"Set-Cookie": self._cookie(token)})
            if path == "/api/invite" and method == "POST":  # what an invite link is for (doesn't use it up)
                self.web._attempt(["invite:" + visitor], time.time())
                try:
                    return self._json(200, self.web.users.invite_info(str(self._body().get("token", "")), time.time()))
                except usersmod.UserError as e:
                    raise ApiError(404, str(e)) from None
            if path == "/api/invite/accept" and method == "POST":
                b = self._body()
                token = self.web.accept_invite(str(b.get("token", "")), str(b.get("username", "")),
                                               str(b.get("password", "")), visitor)
                return self._json(200, {"ok": True}, {"Set-Cookie": self._cookie(token)})
            if path == "/api/pair" and method == "POST":
                return self._pair()
            if path == "/api/passkey/options" and method == "POST":  # signing in with a fingerprint or face
                rp_id, _ = self._rp()
                if not self.web.passkeys.count(rp_id):
                    raise ApiError(404, "no fingerprint or face sign-in has been added at this address")
                return self._json(200, self.web.passkeys.request_options(rp_id))
            if path == "/api/passkey/login" and method == "POST":
                rp_id, origins = self._rp()
                token = self.web.passkey_login(rp_id, origins, self._body(), visitor, local)
                return self._json(200, {"ok": True}, {"Set-Cookie": self._cookie(token)})
            if path == "/api/auth/reset-code" and method == "POST":
                # Forgot the password? A code is written to a file in Craft Conductor's folder, which
                # only someone at this computer can open (a request through a tunnel that hides
                # itself can't); typing it resets. Never over the network.
                if not local:
                    raise ApiError(403, "this only works in a browser on the server's own computer")
                self.web._attempt(["reset-code-made"], time.time())
                return self._json(200, {"ok": True, "file": str(self.web.new_reset_code())})
            if path == "/api/auth/reset-local" and method == "POST":
                # Whoever sits at the server's own computer can go back to the default (the same as
                # `craft-conductor web-password --reset`), with the code from the file.
                if not local:
                    raise ApiError(403, "this only works in a browser on the server's own computer")
                if not self.web.risk("reset-without-code"):
                    self.web.use_reset_code(str(self._body().get("code", "")))
                self.web.reset_to_default()
                return self._json(200, {"ok": True, **self.web.auth.info()})
            # Who's asking: the owner, an invited person, or a person's paired phone (access.py).
            subject = self.web.subject(self._token(), self._device_token(), visitor)
            if subject is not None and not subject.is_owner:
                said = lambda e: access.hide_folders(str(e))
            if subject is None:
                raise ApiError(401, "login required")
            if subject.device and path == "/api/logout":  # a phone signing out forgets its key
                self.web.devices.remove(subject.device)
                self.web.hub.push.unsubscribe(device=subject.device)
                log.info("paired phone %s (%s) signed out", subject.device_name, subject.name)
                return self._json(200, {"ok": True}, {"Set-Cookie": [_gone(self.web.device_cookie), _gone(DEVICE_COOKIE)]})
            if path == "/api/auth/change" and not subject.is_owner:
                raise ApiError(403, "only the owner can change Craft Conductor's password; change yours in Your account")
            if subject.is_owner and self._token() in self.web.first_sign_in and path not in FIRST_SIGN_IN_OK:
                raise ApiError(403, "choose your own password first (Craft Conductor settings → Sign-in)")
            if path == "/api/auth/change" and method == "POST":
                b = self._body()
                token = self.web.change(str(b.get("mode", "")), str(b.get("secret", "")), local)
                return self._json(200, {"ok": True, **self.web.auth.info()}, {"Set-Cookie": self._cookie(token)})
            if path == "/api/logout":
                self.web.logout(self._token())
                return self._json(200, {"ok": True},
                                  {"Set-Cookie": [_gone(self.web.session_cookie), _gone(SESSION_COOKIE)]})
            if path == "/api/account/password" and method == "POST":  # an invited person's own password
                token = self.web.hub_api.account_password(subject, self._body())
                return self._json(200, {"ok": True}, {"Set-Cookie": self._cookie(token)})
            q = {k: v[-1] for k, v in query.items()}
            if path in LOCAL_ONLY and not local:
                raise ApiError(403, "that only works in a browser on the server's own computer")
            handler = self.web.hub_api.routes.get((method, path))
            if handler is not None:
                need, body = access.hub_route_need(method, path), None
                if not subject.is_owner:
                    if need == access.OWNER:
                        self._refuse(subject, method, path)
                        raise ApiError(403, "only the owner of this Craft Conductor can do that")
                    if (method, path) in access.HUB_SERVER_IN_BODY:
                        body = self._body()
                        target = str(body.get("id", ""))
                        if not subject.can(target, need):
                            self._refuse(subject, method, path, target)
                            raise (ApiError(403, "you don't have permission to do that on this server") if subject.sees(target)
                                   else ApiError(404, "there's no server with that id (it may have been removed)"))
                if path not in NOTICE_EXEMPT and not notice.accepted(self.web.hub.root):
                    raise ApiError(428, "accept the notice first")
                if path in RAW_UPLOADS:
                    return self._json(200, handler(q, self))
                if path == "/api/hub/preview/map":  # a map preview's picture
                    return self._send(200, handler(q, {}), "image/png", {"Cache-Control": "private, max-age=86400"})
                if path == "/api/hub/map/tile":  # a square of an explorable map (the page adds ?v= when land is added)
                    return self._send(200, handler(q, {}), "image/png", {"Cache-Control": "private, max-age=3600"})
                if body is None:
                    body = self._body() if method == "POST" else {}
                if path in ("/api/hub/passkeys/options", "/api/hub/passkeys/add",
                            "/api/account/passkeys/options", "/api/account/passkeys/add"):
                    body = {**body, "__rp": self._rp()}  # (from this request's address, not the page's say-so)
                if (method, path) in access.HUB_ROUTES:
                    body = {**body, "__subject": subject}  # (who's asking: from the session, not the page)
                if path in ("/api/hub/phone/subscribe", "/api/hub/phone/prefs"):
                    body = {**body, "__phone": self.web.phone_of(subject, self._device_token())}  # (from its cookie, not the page's say-so)
                if path == "/api/hub/risks" and method == "POST":
                    body = {**body, "__local": local}  # (from this request, not the page's say-so)
                if not subject.is_owner and method == "POST":
                    log.info("%s: %s", subject.name, path.removeprefix("/api/"))
                result = handler(q, body)
                if path == "/api/hub":  # whether "Open folder" buttons can work; who's signed in, and what they may do
                    result = {**access.hub_answer(subject, result, {i: (d.m.config.root, d.m.server_dir) for i, d in list(self.web.hub.daemons.items())}), "local": local,
                              "device": subject.device_name or None,
                              **access.access_info(subject, [s.get("id") for s in result.get("servers", [])])}
                return self._json(200, result)
            if m := SERVER_PATH.match(path):
                sid, path = m.group(1), "/api" + m.group(2)
            elif only := self.web.hub.only():  # single server: the short URLs still work
                sid = only[0]
            else:
                raise ApiError(404, "not found")
            # The server is known before anything is allowed; someone without a grant for it can't
            # tell it from one that doesn't exist.
            if self.web.hub.get(sid) is None:
                raise ApiError(404, "there's no server with that id (it may have been removed)")
            set_current_server(sid)  # (a refusal shows in this server's activity, not another's)
            if not subject.can(sid, access.server_route_need(method, path)):
                self._refuse(subject, method, path, sid)
                if not subject.sees(sid):
                    raise ApiError(404, "there's no server with that id (it may have been removed)")
                raise ApiError(403, "you don't have permission to do that on this server")
            if path not in NOTICE_EXEMPT and not notice.accepted(self.web.hub.root):
                raise ApiError(428, "accept the notice first")
            if path in LOCAL_ONLY and not local:
                raise ApiError(403, "that only works in a browser on the server's own computer")
            api = self.web.api_for(sid)
            set_current_server(api.d.server_id)  # so this server's activity feed shows what happens
            if not subject.is_owner:
                said = lambda e: access.hide_folders(str(e), roots=(api.m.config.root, api.m.server_dir))
            handler = api.routes.get((method, path))
            if handler is None:
                raise ApiError(404, "not found")
            who = "" if subject.is_owner or method != "POST" else                 subject.name + (f" (phone {subject.device_name})" if subject.device else "")
            if who and (path == "/api/manual/upload" or path in RAW_UPLOADS):
                log.info("%s: %s", who, path.removeprefix("/api/"))
            if path == "/api/manual/upload":
                return self._json(200, api.upload(self, q))
            if path in RAW_UPLOADS:
                return self._json(200, handler(q, self))
            if path == "/api/export/download":
                return self._send_file(api.export_file(q.get("name", "")))
            if path == "/api/modpack/make/download":
                filename, data = api.make_modpack_file(q.get("format", ""))
                kind = "application/x-modrinth-modpack+zip" if filename.endswith(".mrpack") else "application/zip"
                return self._send(200, data, kind, {"Content-Disposition": f'attachment; filename="{filename}"'})
            if path == "/api/modsets/export":
                entry = api.modset_export(q.get("name", ""))
                safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", entry["name"]).strip() or "mods"
                return self._send(200, json.dumps(entry, indent=2).encode(), "application/json",
                                  {"Content-Disposition": f'attachment; filename="craft-conductor-mods-{safe}.json"'})
            if path == "/api/doctor/report":
                name = f"craft-conductor-report-{time.strftime('%Y%m%d-%H%M%S')}.zip"
                return self._send(200, api.doctor_report(), "application/zip",
                                  {"Content-Disposition": f'attachment; filename="{name}"'})
            if path == "/api/server-icon" and method == "GET":  # the picture in Minecraft's server list (servericon.py)
                icon = servericon.read(api.m.server_dir)
                if icon is None:
                    raise ApiError(404, "this server has no icon of its own")
                return self._send(200, icon, "image/png", {"Cache-Control": "private, max-age=86400"})
            if path == "/api/players/skin":
                try:
                    png = api.skins.png(q.get("name", ""))
                except SkinError as e:
                    raise ApiError(404, str(e)) from None
                return self._send(200, png, "image/png", {"Cache-Control": "private, max-age=3600"})
            body, current = self._body() if method == "POST" else {}, None
            if (method, path) in access.STARTS_A_CHECK:
                body = {**body, "__who": subject.key}   # (who started it: from the session, not the page)
            if not subject.is_owner and (method, path) in access.BODY_CHECKED:
                current = api.settings({}, {}) if path == "/api/settings" else \
                    setupmod.noted(api.m.config.root).get("world") if path == "/api/setup" else None
                for need in access.body_needs(path, body, current):
                    if not subject.can(sid, need):
                        self._refuse(subject, method, path, sid)
                        raise ApiError(403, "you don't have permission to do that on this server")
            if path == "/api/doctor/fix":
                body = {**body, "__local": local and subject.is_owner}  # (from this request, not the page's say-so)
            if path == "/api/reach" and method == "POST":
                body = {**body, "__any_port": self.web.risk("any-port")}
            if who:
                log.info("%s: %s", who, did(path, body))
            if path == "/api/settings" and method == "POST":
                body = {**body, "__seen": current and current["properties"]}  # (what body_needs compared with; never the page's say-so)
            return self._json(200, access.server_answer(subject, sid, path, handler(q, body),
                                                        roots=(api.m.config.root, api.m.server_dir)))
        except ApiError as e:
            self._note_site(e)
            self._fail(e.status, said(e), e.confirm)
        except HttpError as e:  # a website craft-conductor depends on didn't answer
            log.warning("web request failed: %s", e)
            self._fail(502, e.friendly)
        except (ConfigError, ModError, Unavailable, JavaError, PlayerError, RuntimeError, ValueError, OSError) as e:
            self._note_site(e)
            self._fail(400, said(e))
        except Exception as e:  # pragma: no cover - last resort
            log.exception("web request failed")
            self._fail(500, f"internal error: {said(e)}")

    def _note_site(self, error: Exception) -> None:
        """An answer that's over a site that failed: what exactly it was goes in the log file (#790)."""
        if self.path.partition("?")[0].endswith("/players/skin"):  # (a line for each player's face, also in Activity)
            return
        site = site_error(error)
        if site is not None and site.status not in (400, 404):  # (those: there's no such mod, player...)
            log.warning("web request failed: %s", site)

    def _fail(self, status: int, error: str, confirm: str = "") -> None:
        self._json(status, {"error": error, **({"confirm": confirm} if confirm else {})})

    def _drain(self) -> None:
        """Before any answer: a small request body not read yet (a refused request, or one like
        /api/logout that needs none) is read first. Windows resets a connection closed with data
        still unread, and the browser then gets "connection reset" instead of the answer."""
        if self.command == "POST" and not self._body_read:
            self._body_read = True
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if 0 < length <= MAX_JSON:
                    self._body_done = len(self.rfile.read(length)) == length
            except (ValueError, OSError):
                pass


def setup_options(mojang: Mojang) -> dict:
    """The choices on the setup page."""
    versions, betas, error = [], [], None
    try:
        versions = list(reversed(mojang.releases()))[:40]
        betas = mojang.betas()
    except Exception as e:  # offline: "latest" still works once the network is back
        error = f"couldn't load the list of Minecraft versions: {e}"
        log.warning("couldn't load the list of Minecraft versions: %s", e)
    total = setupmod.total_ram_gb()
    return {
        "loaders": [{"name": n, "label": label, "description": desc, "mods": mods}
                    for n, label, desc, mods in setupmod.LOADER_INFO],
        "versions": versions,
        "betas": betas,
        "versions_error": error,
        "total_ram_gb": round(total, 1) if total else None,
        "memory_gb": setupmod.suggested_memory_gb(total),
        "difficulties": setupmod.DIFFICULTIES,
        "gamemodes": setupmod.GAMEMODES,
        "properties_schema": serverprops.schema(),
    }


def port_used_by(hub, spec: setupmod.SetupSpec, port: int) -> str:
    """Whose a Minecraft port is: another server's here (its name) or Craft Conductor's own; "" for neither."""
    own = next((sid for sid, d in list(hub.daemons.items()) if d.m.config.root == spec.unfinished), None)
    info = hub.port_info(port, exclude=own)
    return info["used_by"] or ("Craft Conductor" if info["craft-conductor"] else "")


def newest_for_loader(http, mojang: Mojang, q: dict) -> dict:
    """What "Newest release" on the setup page means for a server type: the newest release it
    has a build for. The mods don't change it."""
    from .loaders import LOADERS, get_loader
    from .planner import newest_release
    loader = q.get("loader", "")
    if loader not in LOADERS:
        raise ApiError(400, "unknown server type")
    try:
        return {"loader": loader, "minecraft": newest_release(mojang, get_loader(loader, http, mojang))}
    except HttpError as e:
        raise ApiError(502, f"couldn't load the list of Minecraft versions: {e}") from None


def search_mods(provider: ModrinthProvider, q: dict, listed: set[str], default_loader: str,
                default_version: str | None = None) -> dict:
    """Modrinth search for the setup and Mods pages; with ``top=1`` and no query, the 20 most popular."""
    query = q.get("q", "").strip()
    top = q.get("top") == "1"
    if not query and not top:
        return {"results": []}
    loader_name = q.get("loader") or default_loader
    from .loaders import LOADERS
    if loader_name not in LOADERS:
        raise ApiError(400, "unknown loader")
    if not LOADERS[loader_name].mod_loaders:
        return {"results": []}  # vanilla: no mods
    version = q.get("version", default_version) or None  # only mods with a build for it
    if version and not re.fullmatch(r"[A-Za-z0-9.+-]{1,32}", version):
        raise ApiError(400, "bad Minecraft version")
    loaders = LOADERS[loader_name].mod_loaders
    results = provider.search(query, loaders, limit=20, index="relevance" if query else "downloads", minecraft=version)
    for r in results:
        r["listed"] = r["id"] in listed or r["slug"] in listed
    if not version:
        return {"results": results, "hidden": 0, "early_hidden": 0}
    # Only mods with a build for this loader *and* version (the search can't tell).
    return keep_buildable(provider.best_channels([r["id"] for r in results], loaders, version), results,
                          early=q.get("early") == "1")


def tailscale_ip() -> str | None:
    """This computer's Tailscale address, if Tailscale is installed and connected."""
    import shutil
    import subprocess
    from .desktop import NO_WINDOW
    exe = shutil.which("tailscale") or next((p for p in (r"C:\Program Files\Tailscale\tailscale.exe",
                                                         "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
                                              if os.path.exists(p)), None)
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, errors="replace", timeout=4, **NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    ip = out.strip().splitlines()[0].strip() if out.strip() else ""
    try:
        return ip if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10") else None
    except ValueError:
        return None


def _number(value) -> float:
    """A number from a query (0 when it isn't one)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def early_channel(b: dict, mod: str) -> str | None:
    """The early channel a mod was picked with (``"channels": {mod: "beta"}``), if any."""
    channels = b.get("channels")
    value = channels.get(mod) if isinstance(channels, dict) else None
    return value if value in ("beta", "alpha") else None


def run_check(hub, b: dict, work, who: str = "owner") -> dict:
    """A quick mod check: in the background with ``"background": true`` (poll GET
    /api/hub/mods/check?id=...), otherwise answered straight away. ``who`` started it (the
    owner, or an invited person's "user:<id>"): only they, and the owner, can follow it."""
    from . import trial
    if not b.get("background"):
        return work(None)
    hub.checks = {k: v for k, v in hub.checks.items() if v.state == "running" or time.time() - v.started < 600}
    if len(hub.checks) >= 20:
        raise ApiError(429, "too many checks at once; wait for one to finish")
    job = trial.CheckJob(work).start()
    job.who = who
    hub.checks[job.id] = job
    return {"ok": True, "id": job.id}


FILECHECK_KEEP = 600  # seconds a server's file check answers again without checking (when nothing changed)


def list_builds(providers: dict, key: str, loaders: tuple[str, ...], minecraft: str | None) -> dict:
    """Every build of a mod (``key``: "modrinth:<id or slug>" or "curseforge:<id>", or a plain
    Modrinth slug) for these loaders, newest first; each marked with whether it's made for
    ``minecraft``. ``key`` in the answer is the mod's own ("modrinth:<id>"), as held versions use."""
    source, _, mod_id = key.partition(":") if ":" in key else ("modrinth", "", key)
    if source not in ("modrinth", "curseforge") or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", mod_id) or ".." in mod_id:
        raise ApiError(400, "that isn't a mod")
    provider = providers.get(source)
    if provider is None:
        raise ApiError(400, "that mod site isn't available")
    try:
        project = provider.project(mod_id)
        builds = provider.versions(project, loaders)[:500]
    except ModError as e:
        raise ApiError(404, str(e)) from None
    except HttpError as e:
        raise ApiError(502, f"couldn't reach {source.capitalize()}: {e.friendly}") from None
    for v in builds:
        v["here"] = bool(minecraft) and minecraft in v["minecraft"]
    return {"key": project.key, "name": project.name, "minecraft": minecraft, "loaders": list(loaders), "versions": builds}


_RELEASE = re.compile(r"\d+(\.\d+)+")
BUILD_LOADERS = ("neoforge", "fabric", "quilt", "forge")  # server types a picked mod may have a build for instead


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def mod_requirements(provider: ModrinthProvider, mod_id: str, loaders: tuple[str, ...], minecraft: str | None,
                     channel: str = "release", limit: int = 30, curseforge=None, datapack: bool = False) -> dict:
    """Whether a mod has a build for ``minecraft`` (any version when None), and the mods it needs
    (their dependencies too), so pickers can select them along with it. ``mod_id`` is a Modrinth
    mod, or with ``curseforge`` (the CurseForge provider) also ``curseforge:<id>``.

    The Minecraft version and loaders are fixed: the picked mod, and each mod it needs, is looked
    for on the site that names it, then (with ``curseforge``) as the same mod on the other site
    (``from`` says when the picked one comes from there). When one can't be found on either, the
    answer says which chain of mods needs it, where it looked, and which Minecraft versions appear
    to work instead (``suggestions``, never applied here); for the picked mod, also which server
    types have a build for this Minecraft (``builds``) and whether it has a datapack build
    (``datapack``). With ``datapack``, it's that datapack build that's checked (Modrinth only)."""
    from .browse import environment
    from .mods.base import SOURCE_NAMES, ModFile, not_checked, same_project
    from .planner import LOADER_NAMES
    picked_loaders = loaders
    if datapack:
        loaders = DATAPACK_LOADERS
    sites = {"modrinth": provider}
    if curseforge is not None and not datapack and curseforge.handles(loaders):
        sites["curseforge"] = curseforge
    loader_name = LOADER_NAMES.get(picked_loaders[0], picked_loaders[0]) if picked_loaders else ""

    def newest(project_id: str):
        ok = [v for v in provider._versions(project_id, loaders, minecraft) if provider._acceptable(v, channel)
              and (minecraft is None or minecraft in v.get("game_versions", []))]
        return max(ok, key=lambda v: v.get("date_published", "")) if ok else None

    def build(source: str, project) -> dict | None:
        """The build of ``project`` that would be used: what it needs, and its channel; or None."""
        if source == "modrinth":
            version = newest(project.id)
            return None if version is None else {
                "deps": [("modrinth", x) for x in provider.required_projects(version, loaders)],
                "channel": version.get("version_type", "release")}
        spec = ModSpec(source, project.id)
        version = minecraft
        if version is None:  # any version: its newest one
            found = sorted((v for v in sites[source].supported_versions(spec, loaders, channel) if _RELEASE.fullmatch(v)),
                           key=_version_key)
            if not found:
                return None
            version = found[-1]
        try:
            f: ModFile = sites[source].resolve(spec, version, loaders, channel)
        except Unavailable:
            return None
        return {"deps": [(source, x) for x in f.dependencies], "channel": f.channel}

    same: dict[tuple[str, str], Any] = {}

    def counterpart(project, source: str):
        if (project.key, source) not in same:
            same[(project.key, source)] = sites[source].find_same(project)
        return same[(project.key, source)]

    def anywhere(source: str, project, checked: list[str], unchecked: list[str]):
        """(project, site, build) where a build was found, the site that names it first."""
        checked.append(SOURCE_NAMES.get(source, source))
        found = build(source, project)
        if found is not None:
            return project, source, found
        for other_source in [s for s in sites if s != source]:
            name = SOURCE_NAMES.get(other_source, other_source)
            try:
                other = counterpart(project, other_source)
            except ModError as e:
                unchecked.append(not_checked(sites[other_source], e))
                continue
            checked.append(name)
            if other is not None:
                found = build(other_source, other)
                if found is not None:
                    return other, other_source, found
        return None

    def early_channel(source: str, project) -> str | None:
        """With release builds asked for: the early channel (beta, else alpha) a Modrinth mod has a build
        for this Minecraft in, when it has no release one."""
        if channel != "release" or source != "modrinth":
            return None
        try:
            versions = [v for v in provider._versions(project.id, loaders, minecraft) if minecraft in v.get("game_versions", [])]
        except (ModError, HttpError):
            return None
        return next((c for c in ("beta", "alpha") if any(provider._acceptable(v, c) for v in versions)), None)

    def suggestions(chain: list) -> list[str]:
        """Releases every mod in ``chain`` ((site, project), the picked mod first) has a build for."""
        common: set[str] | None = None
        for i, (source, project) in enumerate(chain):
            versions = set()
            options = [(source, project)]
            if i:  # (the picked mod comes from where it was picked; what it needs, from either site)
                for other_source in [s for s in sites if s != source]:
                    try:
                        other = counterpart(project, other_source)
                    except ModError:
                        other = None
                    if other is not None:
                        options.append((other_source, other))
            for site, proj in options:
                try:
                    versions |= sites[site].supported_versions(ModSpec(site, proj.id), loaders, channel)
                except (ModError, HttpError):
                    pass
            common = versions if common is None else common & versions
        found = [v for v in (common or set()) if _RELEASE.fullmatch(v) and v != minecraft]
        return sorted(found, key=_version_key, reverse=True)[:3]

    def builds_elsewhere(project) -> dict:
        """For a picked mod with no build here: the other server types with a build of it for this
        Minecraft, and whether it has a datapack build (from Modrinth's lists)."""
        try:
            on_modrinth = project if project.source == "modrinth" else counterpart(project, "modrinth")
            if on_modrinth is None:
                return {}
            found: set[str] = set()
            for v in provider._versions(on_modrinth.id, (*BUILD_LOADERS, *DATAPACK_LOADERS), minecraft):
                if provider._acceptable(v, channel):
                    found.update(v.get("loaders", []))
        except (ModError, HttpError):
            return {}
        return {"builds": [x for x in BUILD_LOADERS if x in found and x not in picked_loaders],
                "datapack": "datapack" in found}

    root_source, root_id = ("curseforge", mod_id.split(":", 1)[1]) if mod_id.startswith("curseforge:") else ("modrinth", mod_id)
    if root_source not in sites:
        raise ModError("only Modrinth mods have datapack builds here" if datapack else "CurseForge mods need a CurseForge API key")
    project = sites[root_source].project(root_id)
    # (``environment``: where it runs, from Modrinth's tags; a mod on both sides also goes in friends' mods)
    info = {"id": project.id, "slug": project.slug, "name": project.name, "source": root_source,
            "environment": environment(project.client_side, project.server_side)}
    base = {"project": info, "minecraft": minecraft, "loader": loader_name, "chain": [], "checked": [], "suggestions": [],
            "builds": [], "datapack": False}
    checked, unchecked = [], []
    hit = anywhere(root_source, project, checked, unchecked)  # (where it was picked, then the other site)
    if hit is None:
        where = f"Minecraft {minecraft}" if minecraft else "this server type"
        what = f"{project.name}'s datapack has no build" if datapack else f"{project.name} has no {loader_name} build".replace("  ", " ")
        out = {**base, "compatible": False, "reason": f"{what} for {where}", "deps": [], "companions": [],
               "chain": [project.name], "checked": checked, "unchecked": unchecked,
               "suggestions": suggestions([(root_source, project)]) if minecraft else []}
        if minecraft and not datapack:
            out.update(builds_elsewhere(project))
        return out
    used, used_source, root = hit
    if used is not project:  # (no build where it was picked: the same mod on the other site)
        base["from"] = {"source": used_source, "id": used.id, "slug": used.slug, "name": used.name,
                        "site": SOURCE_NAMES.get(used_source, used_source), "picked": SOURCE_NAMES.get(root_source, root_source)}
    base["channel"] = root.get("channel") or "release"
    deps, companions = [], []
    seen, seen_projects = {project.key, used.key}, [project, used]
    queue = [] if datapack else [(src, pid, [(used_source, used)]) for src, pid in root["deps"]]
    failure = None
    while queue and len(seen) < limit:
        source, pid, chain = queue.pop(0)
        if f"{source}:{pid}" in seen:
            continue
        seen.add(f"{source}:{pid}")
        needed_by = chain[-1][1].name
        try:
            dep = sites[source].project(pid) if source in sites else None
        except ModError as e:
            dep, error = None, e
        else:
            error = ModError("CurseForge mods need a CurseForge API key") if dep is None else None
        if dep is None:
            return {**base, "compatible": False, "reason": f"couldn't check a required mod: {error}",
                    "deps": deps, "companions": companions}
        if any(same_project(dep, other) for other in seen_projects if other.source != dep.source):
            continue  # the same mod, already here from the other site
        seen.add(dep.key)
        seen_projects.append(dep)
        if dep.server_side == "unsupported":  # only players need it: it goes in friends' downloads
            companion = build(source, dep)
            companions.append({"id": dep.id, "slug": dep.slug, "name": dep.name, "needed_by": needed_by,
                               "channel": (companion or {}).get("channel")})
            continue
        checked, unchecked = [], []
        hit = anywhere(source, dep, checked, unchecked)
        used, used_source, found = hit if hit else (dep, source, None)
        if used.server_side == "unsupported":
            companions.append({"id": used.id, "slug": used.slug, "name": used.name, "needed_by": needed_by,
                               "channel": (found or {}).get("channel")})
            continue
        if used is not dep:
            seen.add(used.key)
            seen_projects.append(used)
        deps.append({"id": used.id, "slug": used.slug, "name": used.name, "needed_by": needed_by, "source": used_source,
                     "compatible": found is not None, "channel": found["channel"] if found else None,
                     "checked": checked, "environment": environment(used.client_side, used.server_side)})
        if found is None:
            if failure is None:
                failure = (chain + [(source, dep)], checked, unchecked)
            continue
        queue += [(src, x, chain + [(used_source, used)]) for src, x in found["deps"]]
    if queue:
        return {**base, "compatible": False, "reason": "too many required mods to check; check this set before installing",
                "deps": deps, "companions": companions}
    if failure is None:
        return {**base, "compatible": True, "deps": deps, "companions": companions, "reason": ""}
    chain, checked, unchecked = failure
    names = [p.name for _, p in chain]
    needs = "".join(f", which requires {n}" for n in names[2:])
    early = early_channel(*chain[-1]) if minecraft else None
    if early:  # (#133: it has builds, only early ones; adding it asks)
        return {**base, "compatible": False, "deps": deps, "companions": companions, "chain": names, "early": early,
                "checked": checked, "suggestions": [],
                "reason": f"{names[0]} requires {names[1]}{needs}, which only has {early} builds for Minecraft {minecraft} "
                          f"using {loader_name}."}
    reason = (f"{names[0]} requires {names[1]}{needs}, but no compatible {names[-1]} release was found for "
              f"Minecraft {minecraft} using {loader_name}." if minecraft else
              f"{names[0]} requires {names[1]}{needs}, which has no build for this server type.")
    reason += f" Craft Conductor checked {' and '.join(checked)}" + (f" ({'; '.join(unchecked)})" if unchecked else "") + "."
    return {**base, "compatible": False, "deps": deps, "companions": companions, "reason": reason, "chain": names,
            "checked": checked, "suggestions": suggestions(chain) if minecraft else []}


def requirements_query(provider: ModrinthProvider, q: dict, manager=None, curseforge=None) -> dict:
    from .loaders import LOADERS
    mod_id = q.get("id", "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}|curseforge:\d{1,10}", mod_id):
        raise ApiError(400, "bad mod id")
    loader = q.get("loader") or (manager.config.server.loader if manager else "")
    if loader not in LOADERS or not LOADERS[loader].mod_loaders:
        raise ApiError(400, "that server type doesn't run mods")
    version = q.get("version")
    if version is None and manager is not None:
        version = manager.lock.minecraft
    channel = manager.config.updates.mod_channel if manager else "release"
    try:
        return mod_requirements(provider, mod_id, LOADERS[loader].mod_loaders, version or None, curseforge=curseforge,
                                channel=lowest(channel, q.get("channel") if q.get("channel") in ("beta", "alpha") else None),
                                datapack=q.get("datapack") == "1")
    except ModError as e:
        raise ApiError(400, str(e)) from None


def browse_search(browser, q: dict, manager=None) -> dict:
    from .browse import BrowseError
    kind = q.get("type", "mod")
    loader = q.get("loader") or (manager.config.server.loader if manager else None)
    if loader == "vanilla":
        loader = None
    version = q.get("version")
    if version is None and manager is not None:
        version = manager.lock.minecraft or None
    try:
        return browser.search(q.get("source", "modrinth"), kind, q.get("q", "").strip()[:100], loader or None,
                              version or None, q.get("category") or None, q.get("sort", "relevance"),
                              int(q.get("offset", 0) or 0), early=q.get("early") == "1",
                              side=q.get("side") if q.get("side") in ("client", "any") else "server", env=q.get("env", ""))
    except BrowseError as e:
        raise ApiError(400, str(e)) from None


def browse_project(browser, q: dict) -> dict:
    from .browse import BrowseError
    pid = q.get("id", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pid):
        raise ApiError(400, "bad project id")
    try:
        return browser.project(q.get("source", "modrinth"), pid)
    except BrowseError as e:
        raise ApiError(400, str(e)) from None


def browse_categories(browser, q: dict) -> dict:
    from .browse import BrowseError
    try:
        return {"categories": browser.categories(q.get("source", "modrinth"), q.get("type", "mod")),
                "sources": browser.sources}
    except BrowseError as e:
        raise ApiError(400, str(e)) from None


def locations_choosable() -> bool:
    from . import locations
    return locations.choosable() is None


def chosen_folder(value) -> Path | None:
    """A folder on this computer chosen on the page (typed, or picked in the folder browser), as the
    real folder it is; None when none was."""
    from . import folders
    if value in (None, ""):
        return None
    try:
        return folders.check(str(value))
    except folders.FolderError as e:
        raise ApiError(400, str(e)) from None


class UninstallJob:
    """Uninstall Craft Conductor… under way: each step as it goes (two parts may share a key, so a
    step is its key and its label), then the report. ``words``: the page's translations (none: English)."""

    def __init__(self, check_ports: bool = True, words: dict[str, str] | None = None):
        self.id = secrets.token_hex(8)
        self.words = words or {}
        self.check_ports = check_ports  # (servers or backups ticked: a server answering on its port is kept too)
        self.state = "running"
        self.steps: list[dict] = []
        self.report: dict | None = None
        self.error = ""
        self._lock = threading.Lock()

    def progress(self, key: str, label: str, status: str) -> None:
        label = uninstall.said(label, self.words)
        with self._lock:
            last = next((s for s in reversed(self.steps) if s["key"] == key and s["label"] == label), None)
            if last is not None and last["status"] == "working":
                last["status"] = status
            else:
                self.steps.append({"key": key, "label": label, "status": status})

    def finish(self, report: dict) -> None:
        with self._lock:
            self.report, self.state = report, "done"

    def fail(self, error: str) -> None:
        with self._lock:
            self.error, self.state = error, "failed"

    def to_dict(self) -> dict:
        with self._lock:
            return {"id": self.id, "state": self.state, "steps": [dict(s) for s in self.steps], "report": self.report,
                    "error": self.error}


class HubApi:
    """The parts of the API that aren't about one server: the server list, new servers,
    the first-run notice, licenses and craft-conductor's own updates."""

    def __init__(self, web: WebUI):
        self.web = web
        self.hub = web.hub
        self._mojang: Mojang | None = None
        r: dict[tuple[str, str], Callable[[dict, dict], Any]] = {}
        r[("GET", "/api/hub")] = self.overview
        r[("GET", "/api/hub/setup")] = self.new_server_options
        r[("GET", "/api/hub/setup/newest")] = lambda q, b: newest_for_loader(self.hub.http, self._get_mojang(), q)
        r[("GET", "/api/hub/mods/requires")] = lambda q, b: requirements_query(
            ModrinthProvider(self.hub.http), q, curseforge=CurseForgeProvider(self.hub.http, self.curseforge_key_now()))
        r[("GET", "/api/hub/mods/search")] = lambda q, b: search_mods(ModrinthProvider(self.hub.http), q, set(), "fabric")
        r[("GET", "/api/hub/modpack/preview")] = self.modpack_preview
        r[("POST", "/api/hub/create")] = self.create
        r[("POST", "/api/hub/remote-install")] = self.remote_install
        r[("POST", "/api/hub/remote-install/open")] = self.remote_install_open
        r[("POST", "/api/hub/network")] = self.network
        r[("POST", "/api/hub/network/apply")] = self.apply_network
        r[("POST", "/api/hub/share")] = self.save_share
        r[("GET", "/api/hub/port")] = self.port_check
        r[("POST", "/api/hub/stage")] = self.stage
        r[("POST", "/api/hub/manual/needed")] = self.manual_needed
        r[("POST", "/api/hub/manual/stage")] = self.manual_stage
        r[("POST", "/api/hub/manual/look")] = self.manual_look
        r[("GET", "/api/hub/manual/folders")] = self.hand_folders_info
        r[("POST", "/api/hub/manual/folders")] = self.save_hand_folders
        r[("GET", "/api/hub/folders")] = self.folder_list
        r[("POST", "/api/hub/open")] = self.open_folder
        r[("POST", "/api/hub/quit")] = self.quit
        r[("GET", "/api/hub/curseforge")] = self.curseforge_info
        r[("POST", "/api/hub/curseforge")] = self.save_curseforge
        r[("POST", "/api/hub/share/public-ip")] = self.use_public_ip
        r[("GET", "/api/hub/remote")] = self.remote_info
        r[("GET", "/api/hub/conflicts")] = self.conflicts_info
        r[("POST", "/api/hub/conflicts")] = self.save_conflicts
        r[("GET", "/api/hub/passkeys")] = self.passkey_list
        r[("POST", "/api/hub/passkeys/options")] = self.passkey_options
        r[("POST", "/api/hub/passkeys/add")] = self.passkey_add
        r[("POST", "/api/hub/passkeys/remove")] = self.passkey_remove
        r[("POST", "/api/hub/remote/tls")] = self.save_tls
        r[("POST", "/api/hub/devices/pair")] = self.pair_device
        r[("POST", "/api/hub/devices/remove")] = self.remove_device
        r[("POST", "/api/hub/devices/cancel-pairing")] = self.cancel_pairing
        r[("GET", "/api/hub/users")] = self.people
        r[("POST", "/api/hub/users/invite")] = self.invite_person
        r[("POST", "/api/hub/users/update")] = self.update_person
        r[("POST", "/api/hub/users/remove")] = self.remove_person
        r[("POST", "/api/hub/users/new-link")] = self.new_person_link
        r[("POST", "/api/hub/users/cancel-link")] = self.cancel_person_link
        r[("GET", "/api/account")] = self.account
        r[("POST", "/api/account/password")] = lambda q, b: None  # handled by the request handler (a new session cookie)
        r[("POST", "/api/account/passkeys/options")] = self.account_passkey_options
        r[("POST", "/api/account/passkeys/add")] = self.account_passkey_add
        r[("POST", "/api/account/passkeys/remove")] = self.account_passkey_remove
        r[("GET", "/api/hub/discord")] = self.discord_info
        r[("POST", "/api/hub/discord")] = self.save_discord
        r[("GET", "/api/hub/discord/guilds")] = lambda q, b: {"guilds": self._discord().guilds()}
        r[("GET", "/api/hub/discord/channels")] = lambda q, b: {"channels": self._discord().channels(q.get("guild", ""))}
        r[("POST", "/api/hub/discord/status")] = self.discord_status
        r[("GET", "/api/hub/memory")] = lambda q, b: self.hub.memory_plan(q.get("adding") or None)
        r[("GET", "/api/hub/discord/roles")] = lambda q, b: {"roles": self._discord().roles(q.get("guild", ""))}
        r[("POST", "/api/hub/discord/whitelist")] = self.discord_whitelist
        r[("POST", "/api/hub/mods/check")] = self.check_mods
        r[("POST", "/api/hub/mods/filecheck")] = self.setup_filecheck
        r[("GET", "/api/hub/mods/versions")] = self.setup_versions
        r[("GET", "/api/hub/mods/check")] = self.check_status
        r[("POST", "/api/hub/trial")] = self.start_trial
        r[("GET", "/api/hub/trial")] = self.trial_status
        r[("POST", "/api/hub/trial/cancel")] = self.cancel_trial
        r[("GET", "/api/hub/upnp")] = lambda q, b: self.hub.upnp_status()
        r[("GET", "/api/hub/playit")] = lambda q, b: self.hub.playit_status()
        r[("POST", "/api/hub/playit/install")] = lambda q, b: self.hub.playit_install()
        r[("GET", "/api/hub/autostart")] = self.autostart_status
        r[("POST", "/api/hub/autostart")] = self.set_autostart
        r[("POST", "/api/hub/upnp")] = self.set_upnp
        r[("POST", "/api/hub/preview")] = self.start_preview
        r[("GET", "/api/hub/preview")] = self.preview_status
        r[("GET", "/api/hub/preview/map")] = self.preview_map
        r[("POST", "/api/hub/preview/cancel")] = self.cancel_preview
        r[("POST", "/api/hub/preview/gallery")] = self.start_gallery
        r[("GET", "/api/hub/preview/gallery")] = self.gallery_status
        r[("POST", "/api/hub/preview/gallery/cancel")] = self.cancel_gallery
        r[("GET", "/api/hub/map")] = self.map_info
        r[("GET", "/api/hub/map/tile")] = self.map_tile
        r[("GET", "/api/hub/map/biome")] = self.map_biome
        r[("GET", "/api/hub/map/poi")] = self.map_poi
        r[("POST", "/api/hub/map/explore")] = self.map_explore
        r[("POST", "/api/hub/map/stop")] = self.map_stop
        r[("GET", "/api/hub/saves")] = self.saves
        r[("POST", "/api/hub/import")] = self.import_server
        r[("GET", "/api/hub/exports")] = lambda q, b: {"folder": str(self.hub.exports_dir), "exports": self.hub.exports_list()}
        r[("GET", "/api/hub/locations")] = self.locations_info
        r[("POST", "/api/hub/locations")] = self.save_locations
        r[("POST", "/api/hub/folders/new")] = self.new_folder
        r[("POST", "/api/hub/folders/pick")] = self.pick_folder
        r[("GET", "/api/hub/browse/search")] = lambda q, b: browse_search(self.browser(), q)
        r[("GET", "/api/hub/browse/project")] = lambda q, b: browse_project(self.browser(), q)
        r[("GET", "/api/hub/browse/categories")] = lambda q, b: browse_categories(self.browser(), q)
        r[("GET", "/api/hub/firewall-rules")] = self.firewall_rules
        r[("POST", "/api/hub/firewall/remove")] = self.firewall_remove
        r[("GET", "/api/hub/copies")] = self.server_copies
        r[("POST", "/api/hub/delete")] = self.delete_server
        r[("GET", UNINSTALL)] = self.uninstall_plan
        r[("POST", UNINSTALL)] = self.uninstall_start
        r[("GET", UNINSTALL_PROGRESS)] = self.uninstall_progress
        r[("GET", "/api/notice")] = lambda q, b: {"accepted": notice.accepted(self.hub.root), "version": notice.NOTICE_VERSION,
                                                  "title": notice.TITLE, "points": notice.POINTS}
        r[("POST", "/api/notice/accept")] = self.accept_notice
        r[("GET", "/api/hub/guide")] = self.guide_status
        r[("GET", "/api/hub/phone")] = self.phone_info
        r[("POST", "/api/hub/phone/subscribe")] = self.phone_subscribe
        r[("POST", "/api/hub/phone/unsubscribe")] = self.phone_unsubscribe
        r[("POST", "/api/hub/phone/test")] = self.phone_test
        r[("POST", "/api/hub/phone/prefs")] = self.phone_prefs
        r[("POST", "/api/hub/phone/remove")] = self.phone_remove
        r[("POST", "/api/hub/phone/tailscale")] = self.phone_tailscale
        r[("GET", "/api/hub/cloudflare")] = self.cloudflare_info
        r[("POST", "/api/hub/cloudflare/download")] = self.cloudflare_download
        r[("POST", "/api/hub/cloudflare/start")] = self.cloudflare_start
        r[("POST", "/api/hub/cloudflare/stop")] = self.cloudflare_stop
        r[("GET", "/api/hub/cloud")] = self.cloud_info
        r[("POST", "/api/hub/cloud/download")] = self.cloud_download
        r[("POST", "/api/hub/cloud/signin")] = self.cloud_signin
        r[("POST", "/api/hub/cloud/signin/cancel")] = self.cloud_signin_cancel
        r[("POST", "/api/hub/cloud/signin/finish")] = self.cloud_signin_finish
        r[("POST", "/api/hub/cloud/s3")] = self.cloud_s3
        r[("POST", "/api/hub/cloud/test")] = self.cloud_test
        r[("POST", "/api/hub/cloud/disconnect")] = self.cloud_disconnect
        r[("GET", "/api/hub/risks")] = self.risks_info
        r[("POST", "/api/hub/risks")] = self.set_risk
        r[("GET", "/api/hub/singleplayer")] = self.sp_list
        r[("POST", "/api/hub/singleplayer")] = self.sp_create
        r[("POST", "/api/hub/singleplayer/edit")] = self.sp_edit
        r[("POST", "/api/hub/singleplayer/delete")] = self.sp_delete
        r[("POST", "/api/hub/singleplayer/check")] = self.sp_check
        r[("POST", "/api/hub/singleplayer/filecheck")] = self.sp_filecheck
        r[("GET", "/api/hub/singleplayer/versions")] = self.sp_versions
        r[("POST", "/api/hub/singleplayer/preview")] = self.sp_preview
        r[("POST", "/api/hub/singleplayer/install")] = self.sp_install
        r[("POST", "/api/hub/guide")] = self.guide_action
        r[("GET", "/api/licenses")] = lambda q, b: licenses.as_dict()
        r[("GET", "/api/self-update")] = self.self_update_status
        r[("POST", "/api/self-update/check")] = self.check_self_update
        r[("POST", "/api/self-update/apply")] = self.apply_self_update
        r[("POST", "/api/self-update/later")] = self.defer_self_update
        r[("POST", "/api/self-update/channel")] = self.set_update_channel
        self.routes = r
        self.uninstall_runner: uninstall.Runner | None = None  # (None: uninstall.SystemRunner; tests: one that only records)
        self.uninstall_env: dict[str, str] | None = None       # (None: os.environ; tests: folders in a temporary one)
        self.uninstall_job: UninstallJob | None = None
        self._uninstall_lock = threading.Lock()
        self._uninstall_looked = uninstall.Looked()  # (what the window's last list found in the games: for the next tick)

    def overview(self, q, b) -> dict:
        hub = self.hub
        return {
            "version": __version__,
            "single": hub.is_single,
            "notice_accepted": notice.accepted(hub.root),
            "self_update": hub.self_update_info(),
            "update_result": hub.update_result(),
            "update_channel": hub.update_channel(),
            "auth": self.web.auth.info(),
            "home": str(hub.home),
            # (the page asks once where files go: locations.py)
            "locations": {"chosen": True, "choosable": False} if hub.is_single else
                         {"chosen": hub.locations()["chosen"], "choosable": locations_choosable()},
            "network_access": hub.web.host in ("0.0.0.0", "::"),
            "servers": hub.summary(),
            # (what was put right after Craft Conductor was stopped half-way: the page says it once, #200)
            "recovered": [{"sid": sid, "message": d.m.recovered["message"], "time": d.m.recovered["time"]}
                          for sid, d in sorted(hub.daemons.items())
                          if getattr(d.m, "recovered", None) and time.time() - d.m.recovered["time"] < 86400],
            # (the servers' messages that went to Discord and phones, for the bell: the page takes new ones, #241)
            # (only those newer than the page has: notices_since, asked every 2 s)
            "notices": [n for n in list(hub.notices) if n["time"] > max(_number(q.get("notices_since")), time.time() - 86400)],
            "share": hub.share_status() if not hub.is_single else None,
            "guide": None if hub.is_single else self._guide_state(),
            "health": [*(hub._health.warnings if getattr(hub, "_health", None) else []),  # (checked every minute: health.py)
                       *({"id": f"risk-{name}", "level": "warn", "title": "A safety rule is switched off:", "risk": configmod.RISKS[name],
                          "detail": configmod.RISKS[name] + ". Craft Conductor settings → Advanced"
                                    + (" (set in craft-conductor.toml)" if name in hub.web.risks_in_file else "")}
                         for name in hub.web.accept_risks)],
            "risks": list(hub.web.accept_risks),
        }

    def modpack_preview(self, q, b) -> dict:
        """The mods a selected Modrinth or CurseForge modpack would add, for the setup management drawer."""
        from . import modpack
        version = str(q.get("version", ""))
        try:
            if version.startswith("curseforge:"):
                from . import curseforgepack
                return curseforgepack.preview(self.hub.http, self.browser().cf_key, version)
            return modpack.preview(self.hub.http, version)
        except (ModError, HttpError) as e:
            raise ApiError(400 if isinstance(e, ModError) else 502, str(e)) from None

    # ------------------------------------------- modded single-player games
    def _sp(self):
        from . import singleplayer
        if self.hub.is_single:
            raise ApiError(400, "single-player games need the full Craft Conductor (not `craft-conductor run`)")
        return singleplayer

    def sp_list(self, q, b) -> dict:
        sp = self._sp()
        return {"games": sp.games(self.hub), "loaders": list(sp.LOADERS)}

    def sp_create(self, q, b) -> dict:
        sp = self._sp()
        try:
            pins = sp.check_pins(b.get("pins"))
            game = sp.create(self.hub, name=b.get("name"), loader=b.get("loader"), minecraft=b.get("minecraft"),
                             mods=b.get("mods") or [], memory_gb=b.get("memory_gb"))
            return sp.save(self.hub, {**game, "pins": pins}) if pins else game
        except sp.SingleplayerError as e:
            raise ApiError(400, str(e)) from None

    def sp_edit(self, q, b) -> dict:
        sp = self._sp()
        try:
            game = sp.load(self.hub, str(b.get("id", "")))
            recipe = sp.check_recipe(b.get("name", game["name"]), b.get("loader", game["loader"]),
                                     b.get("minecraft", game["minecraft"]), b.get("mods", game["mods"]),
                                     b.get("memory_gb", game["memory_gb"]))
            if recipe["loader"] != game["loader"] and game.get("installed"):
                raise sp.SingleplayerError("a game's mod loader can't change once it's installed: make a new game instead")
            if "pins" in b:
                recipe["pins"] = sp.check_pins(b.get("pins"))
            return sp.save(self.hub, {**game, **recipe})
        except sp.SingleplayerError as e:
            raise ApiError(400, str(e)) from None

    def sp_delete(self, q, b) -> dict:
        sp = self._sp()
        try:
            sp.load(self.hub, str(b.get("id", "")))
            sp.delete(self.hub, str(b.get("id", "")))
        except sp.SingleplayerError as e:
            raise ApiError(404, str(e)) from None
        return {"ok": True}

    def _sp_pack(self, game_id: str) -> tuple[dict, dict]:
        sp = self._sp()
        try:
            game = sp.load(self.hub, game_id)
            return game, sp.resolve(self.hub, game)
        except sp.SingleplayerError as e:
            raise ApiError(400, str(e)) from None
        except HttpError as e:
            raise ApiError(502, f"couldn't reach Modrinth or Mojang: {e.friendly}") from None

    @staticmethod
    def _sp_mods(pack: dict) -> list[dict]:
        """Display-safe resolved mod metadata shared by single-player check and preview."""
        def one(m, manual=False):
            return {"name": m["name"], "project": m.get("project"), "source": m.get("source", "modrinth"),
                    "version": m.get("version", ""), "version_id": m.get("version_id"), "channel": m.get("channel", "release"),
                    "needed_by": m.get("needed_by"), "selected": bool(m.get("selected")),
                    "requested": m.get("requested"), "manual": manual}
        return [one(m) for m in pack["mods"]] + [one(m, True) for m in pack["manual"]]

    def sp_check(self, q, b) -> dict:
        """What installing (or updating) the game now would put in."""
        sp = self._sp()
        game, pack = self._sp_pack(str(b.get("id", "")))
        return {"id": game["id"], "minecraft": pack["minecraft"], "loader": pack["loader"],
                "problems": sp.problems(self.hub, game, pack, fixes=False),
                "loader_version": pack["loader_version"], "changes": sp.changes(game.get("installed"), pack),
                "skipped": pack["skipped"], "manual": pack["manual"], "mods": self._sp_mods(pack)}

    def sp_preview(self, q, b) -> dict:
        """Resolve unsaved single-player choices so the editor can show dependencies and versions."""
        sp = self._sp()
        try:
            recipe = sp.check_recipe(str(b.get("name") or "Preview"), b.get("loader"), b.get("minecraft"),
                                     b.get("mods") or [], b.get("memory_gb") or 4)
            recipe["pins"] = sp.check_pins(b.get("pins"))
            pack = sp.resolve(self.hub, recipe)
        except sp.SingleplayerError as e:
            raise ApiError(400, str(e)) from None
        except HttpError as e:
            raise ApiError(502, f"couldn't reach Modrinth or Mojang: {e.friendly}") from None
        return {"minecraft": pack["minecraft"], "loader": pack["loader"], "loader_version": pack["loader_version"],
                "skipped": pack["skipped"], "mods": self._sp_mods(pack)}

    def _sp_recipe_pack(self, b: dict) -> tuple[dict, dict]:
        """A game from the editor (saved or not), resolved: its recipe and its pack."""
        sp = self._sp()
        try:
            recipe = sp.check_recipe(str(b.get("name") or "Preview"), b.get("loader"), b.get("minecraft"),
                                     b.get("mods") or [], b.get("memory_gb") or 4)
            recipe["pins"] = sp.check_pins(b.get("pins"))
            return recipe, sp.resolve(self.hub, recipe)
        except sp.SingleplayerError as e:
            raise ApiError(400, str(e)) from None
        except HttpError as e:
            raise ApiError(502, f"couldn't reach Modrinth or Mojang: {e.friendly}") from None

    def sp_filecheck(self, q, b) -> dict:
        """Will the game start with these mods (filecheck.py), with fixes: in the background (poll
        GET /api/hub/mods/check?id=...)."""
        sp = self._sp()
        recipe, pack = self._sp_recipe_pack(b)
        return run_check(self.hub, {"background": True}, lambda progress: {
            "minecraft": pack["minecraft"], "problems": sp.problems(self.hub, recipe, pack, progress=progress)})

    def sp_versions(self, q, b) -> dict:
        """Every build of a mod for a game's mod loader (Change version)."""
        from .loaders import LOADERS
        loader = str(q.get("loader", ""))
        if loader not in self._sp().LOADERS:
            raise ApiError(400, "pick Fabric, Quilt, NeoForge or Forge")
        return list_builds({"modrinth": ModrinthProvider(self.hub.http)}, str(q.get("key", "")), LOADERS[loader].mod_loaders,
                           str(q.get("minecraft") or "") or None)

    def sp_install(self, q, b) -> dict:
        """Put the game into this computer's launchers (the same page friends use to join), and keep
        a note of what went in. Only from a browser on this computer (LOCAL_ONLY)."""
        from . import joinui
        sp = self._sp()
        game, pack = self._sp_pack(str(b.get("id", "")))
        broken = sp.problems(self.hub, game, pack, fixes=False)
        if broken:  # (the game wouldn't start: fix it in the editor first)
            raise ApiError(409, "Minecraft wouldn't start with these mods: " + broken[0]["text"] +
                           "\nFix it in Edit → Manage Mods first.")
        pages = self.hub.__dict__.setdefault("_play_pages", {})  # (what for, a game or a server -> its page)
        mine = pages.get(f"game:{game['id']}")
        if mine is not None and mine.running and mine.invite is None and not mine.done.is_set():
            mine.open_page()  # (it's going in right now: that page again)
            return {"ok": True, "url": mine.url}
        for old in (mine, getattr(self.hub, "_play_ui", None)):
            if old is not None and not old.done.is_set() and not old.running:
                old.stop()
        ui = joinui.JoinUI(None, pack=pack, http=self.hub.http)
        url = ui.start()
        self.hub._play_ui = pages[f"game:{game['id']}"] = ui
        hub = self.hub

        def note(results):  # as soon as a launcher has it (the page may stay open a while)
            ok = [r for r in results if r.get("ok")]
            try:
                if ok:
                    fresh = sp.load(hub, game["id"])
                    sp.save(hub, {**fresh, "installed": sp.summary(pack), "launchers": sorted({r["launcher"] for r in ok})})
            except sp.SingleplayerError:
                pass  # (the game was deleted meanwhile)
        ui.note = note

        def run():
            try:
                ui.wait()
            finally:
                ui.stop()
        threading.Thread(target=run, daemon=True, name="singleplayer-install").start()
        threading.Thread(target=opener.open_url, args=(url,), daemon=True).start()
        return {"ok": True, "url": url}

    # ------------------------------------------------- the phone app (push)
    def _port(self) -> int:
        return self.web.httpd.server_address[1] if self.web.httpd else self.web.port

    def _tailscale_port(self) -> int:
        """Where `tailscale serve` should point: Tailscale's own way in (tunnels.py), once there is one."""
        return self.web.doors.port("tailscale") or int(self.web.doors.saved_tailscale().get("port") or 0) or self._port()

    def phone_info(self, q, b) -> dict:
        from . import tailscale
        ts = tailscale.status(self._tailscale_port()) if q.get("tailscale") == "1" else None
        if ts and ts["serving"]:
            self._allow_host(ts["name"])  # (it's offered as the secure address)
        subject = b.get("__subject") or access.OWNER_SUBJECT
        if not subject.is_owner:  # (only their own devices, and nothing about this computer)
            return {"public_key": self.hub.push.public_key(), "devices": self.hub.push.subscriptions(who=subject.key),
                    "tailscale": None, "secure_url": None, "strong": True}
        return {"public_key": self.hub.push.public_key(), "devices": self.hub.push.subscriptions(),
                "tailscale": ts, "secure_url": f"https://{ts['name']}/" if ts and ts["serving"] and ts["name"] else None,
                "strong": self.web.remote_ok(), "funnel_allowed": self.web.risk("tailscale-funnel")}

    @staticmethod
    def _who(b) -> str | None:
        """Whose notification devices a request may touch: an invited person only their own (the owner any)."""
        subject = b.get("__subject") or access.OWNER_SUBJECT
        return None if subject.is_owner else subject.key

    def phone_subscribe(self, q, b) -> dict:
        from .push import PushError
        keys = b.get("keys") if isinstance(b.get("keys"), dict) else {}
        try:
            sub = self.hub.push.subscribe(b.get("endpoint"), keys.get("p256dh", ""), keys.get("auth", ""), b.get("name", ""),
                                          who=(b.get("__subject") or access.OWNER_SUBJECT).key,
                                          auto=b.get("auto") is True, was=b.get("was"),
                                          device=b.get("__phone") or "")
        except PushError as e:
            raise ApiError(400, str(e)) from None
        return {"ok": True, "device": sub}

    def phone_unsubscribe(self, q, b) -> dict:
        return {"ok": True, "removed": self.hub.push.unsubscribe(endpoint=str(b.get("endpoint", "")), who=self._who(b),
                                                                 off=b.get("signing_out") is not True)}

    def phone_test(self, q, b) -> dict:
        """A test notification to this device (it names itself by its push address)."""
        endpoint = str(b.get("endpoint", ""))
        with self.hub.push.lock:
            match = [s["id"] for s in self.hub.push._load().get("subscriptions", [])
                     if s["endpoint"] == endpoint and (self._who(b) is None or s.get("who") == self._who(b))]
        if not match:
            raise ApiError(404, "notifications aren't on for this device")
        results = self.hub.push.send_now({"title": "Craft Conductor", "body": "Notifications work on this device.",
                                          "url": "/", "tag": "test"}, only=match[0])
        return {"ok": all(r["ok"] for r in results), "results": results}

    def phone_prefs(self, q, b) -> dict:
        """Which notifications this device gets (it names itself by its push address); with
        "kinds", change them."""
        from .push import KINDS, PushError
        endpoint = str(b.get("endpoint", ""))
        try:
            if "kinds" in b:
                if not isinstance(b["kinds"], list):
                    raise ApiError(400, "kinds must be a list")
                kinds = self.hub.push.set_kinds(endpoint, b["kinds"], who=self._who(b))
            else:
                kinds = self.hub.push.kinds_for(endpoint, who=self._who(b))
        except PushError as e:
            raise ApiError(404, str(e)) from None
        if kinds is None:
            raise ApiError(404, "notifications aren't on for this device")
        # (whether it's the signed-in person's: a device the person before signed in on stays theirs until it's
        # turned on again, and the page does that by itself, #313)
        subject = b.get("__subject") or access.OWNER_SUBJECT
        yours = self.hub.push.who_of(endpoint) == subject.key
        if yours:
            self.hub.push.on_phone(endpoint, subject.key, b.get("__phone") or "")
        return {"kinds": kinds, "all": KINDS, "yours": yours}

    def phone_remove(self, q, b) -> dict:
        n = self.hub.push.unsubscribe(sub_id=str(b.get("id", "")), off=True)
        if not n:
            raise ApiError(404, "no such device")
        return {"ok": True, "devices": self.hub.push.subscriptions()}

    def phone_tailscale(self, q, b) -> dict:
        """Reach the control panel over trusted HTTPS with Tailscale (the phone app needs it), or stop."""
        from . import tailscale
        if self.hub.is_single:
            raise ApiError(400, "the phone app needs the full Craft Conductor (not `craft-conductor run`)")
        if b.get("on") is False:
            self.web.doors.tailscale_off(tailscale.unserve)
            if self._port() and tailscale.status(self._port())["serving"]:  # (from an earlier version)
                tailscale.unserve()
            return {"ok": True, "tailscale": tailscale.status(self._tailscale_port())}
        funnel = b.get("funnel") is True
        if funnel and not self.web.risk("tailscale-funnel"):
            raise ApiError(403, "putting the control panel on the internet with Funnel is switched off: "
                                "Craft Conductor settings → Advanced")
        if not self.web.remote_ok():
            raise ApiError(400, "first set a strong password (" + webauth.STRONG_RULES + "): the phone signs in from another device")
        st = tailscale.status(self._tailscale_port())
        if not st["installed"]:
            raise ApiError(400, "Tailscale isn't installed on this computer: get it from tailscale.com/download, sign in, then try again")
        if not st["running"] or not st["name"]:
            raise ApiError(400, "Tailscale is installed but not signed in and connected on this computer")
        if self._port() and tailscale.status(self._port())["serving"]:  # (an earlier version pointed it at the usual port)
            tailscale.unserve()
        if not funnel and st["funnel"]:  # (off the internet again: only your own devices)
            tailscale.unserve(True)
        r = self.web.doors.tailscale_on(st["name"], funnel, lambda port, f: tailscale.serve(port, f))
        if not r["ok"]:
            return {"ok": False, "message": r["message"], "enable_url": r["enable_url"], "tailscale": st}
        self._allow_host(st["name"])
        log.info("the control panel is on %s over HTTPS (Tailscale%s)", st["name"],
                 ", Funnel: on the internet for anyone" if funnel else ", only your own devices")
        return {"ok": True, "url": f"https://{st['name']}/", "tailscale": tailscale.status(self._tailscale_port())}

    # ------------------------------------------------ Cloudflare quick tunnel
    def cloudflare_info(self, q, b) -> dict:
        return {**self.web.doors.quick_info(), "strong": self.web.remote_ok()}

    def cloudflare_download(self, q, b) -> dict:
        """Download Cloudflare's program (cloudflared), checked: only when the owner presses the button."""
        self.web.doors.download(self.hub.http)
        return self.cloudflare_info(q, b)

    def cloudflare_start(self, q, b) -> dict:
        """Open the control panel to the internet for a few hours (cloudflare.HOURS)."""
        from .tunnel import AgentError
        if not self.web.remote_ok():
            raise ApiError(400, "first set a strong password (" + webauth.STRONG_RULES + "): anyone on the internet can reach the sign-in page")
        try:
            info = self.web.doors.start_quick()
        except AgentError as e:
            raise ApiError(400, str(e)) from None
        except OSError as e:
            raise ApiError(500, f"cloudflared couldn't be started: {e}") from None
        return {**info, "strong": True}

    def cloudflare_stop(self, q, b) -> dict:
        self.web.doors.stop_quick("asked")
        log.info("the control panel is off the internet again (Cloudflare tunnel stopped)")
        return self.cloudflare_info(q, b)

    # ------------------------------------------------ cloud backups (cloud.py)
    def cloud_info(self, q, b) -> dict:
        """The connected cloud, and which servers copy their backups there."""
        using = {sid for sid, d in self.hub.daemons.items() if d.m.config.backups.cloud}
        names = [s["name"] for s in self.hub.summary() if s["id"] in using] if using else []
        return {**self.hub.cloud.info(), "servers": len(using), "names": names}

    def cloud_download(self, q, b) -> dict:
        """Download rclone, checked: only when the owner connects a cloud."""
        self.hub.cloud.download_tool()
        return self.cloud_info(q, b)

    def cloud_signin(self, q, b) -> dict:
        """Google Drive, Dropbox or OneDrive: rclone waits here for their sign-in (SignIn, from any device)."""
        from .cloud import SIGN_IN, CloudError
        service = str(b.get("service") or "")
        if service not in SIGN_IN:
            raise ApiError(400, "choose Google Drive, Dropbox or OneDrive")
        try:
            lang = str(b.get("lang") or "")
            self.hub.cloud.start_signin(service, str(b.get("client_id") or "").strip()[:200],
                                        str(b.get("client_secret") or "").strip()[:200],
                                        # (the page the browser ends on: in the panel's language, its button back to
                                        # the panel on this computer, #530)
                                        lang=lang if lang in LANGUAGES else "en", back=str(b.get("back") or "")[:200])
        except CloudError as e:
            raise ApiError(400, str(e)) from None
        except OSError as e:
            raise ApiError(500, f"rclone couldn't be started: {e}") from None
        return self.cloud_info(q, b)

    def cloud_signin_finish(self, q, b) -> dict:
        """On a phone or another device: the address the browser ended on, for rclone waiting here."""
        from .cloud import CloudError
        try:
            self.hub.cloud.finish_signin(str(b.get("url") or "")[:4096])
        except CloudError as e:
            raise ApiError(400, str(e)) from None
        return self.cloud_info(q, b)

    def cloud_signin_cancel(self, q, b) -> dict:
        self.hub.cloud.cancel_signin()
        return self.cloud_info(q, b)

    def cloud_s3(self, q, b) -> dict:
        """S3-style storage: its keys, tried before they're kept."""
        from .cloud import CloudError
        try:
            self.hub.cloud.connect_s3(str(b.get("provider") or ""), str(b.get("endpoint") or ""), str(b.get("region") or ""),
                                      str(b.get("bucket") or ""), str(b.get("key_id") or ""), str(b.get("secret") or ""))
        except CloudError as e:
            raise ApiError(400, f"Not connected: {e}") from None
        return self.cloud_info(q, b)

    def cloud_test(self, q, b) -> dict:
        from .cloud import CloudError
        try:
            space = self.hub.cloud.test()
        except CloudError as e:
            raise ApiError(400, f"The cloud didn't answer: {e}") from None
        return {**self.cloud_info(q, b), "space": space}

    def cloud_disconnect(self, q, b) -> dict:
        self.hub.cloud.disconnect()
        return self.cloud_info(q, b)

    # ------------------------------------------------ safety rules switched off
    def risks_info(self, q, b) -> dict:
        web = self.hub.web
        return {"risks": [{"name": k, "text": v, "on": k in web.accept_risks, "in_file": k in web.risks_in_file}
                          for k, v in configmod.RISKS.items()]}

    def set_risk(self, q, b) -> dict:
        """Switch a safety rule off (only from a browser on this computer) or back on (from anywhere)."""
        name, on = str(b.get("name", "")), b.get("on") is True
        if name not in configmod.RISKS:
            raise ApiError(400, "unknown setting")
        web = self.hub.web
        if not on and name in web.risks_in_file:
            raise ApiError(409, "that's set in craft-conductor.toml ([web] accept_risks): change it there")
        if on and not b.get("__local"):
            raise ApiError(403, "switching a safety rule off only works in a browser on the server's own computer")
        chosen = [x for x in configmod.RISKS if x in ({*self.hub._hub_file().get("web", {}).get("accept_risks", []), name}
                                                       if on else set(self.hub._hub_file().get("web", {}).get("accept_risks", [])) - {name})]
        self.hub.save_web(accept_risks=chosen)
        web.accept_risks = [x for x in configmod.RISKS if x in {*chosen, *web.risks_in_file}]
        (log.warning if on else log.info)("safety rule %s: %s", "switched off" if on else "back on", configmod.RISKS[name])
        return self.risks_info(q, b)

    def _allow_host(self, name: str) -> None:
        """Let the control panel answer at this host name (Tailscale's address for this computer)."""
        if name and name not in self.hub.web.allowed_hosts:
            self.hub.save_web(allowed_hosts=sorted({*self.hub.web.allowed_hosts, name}))

    def _guide_state(self) -> dict:
        from . import guide
        g = guide.state(self.hub)
        # Someone who already has a server doesn't need it offered (Help still starts it).
        has_server = any(not d.setup_pending for d in list(self.hub.daemons.values()))
        return {**g, "asked": g["asked"] or has_server}

    def guide_status(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "the guide needs the full Craft Conductor (not `craft-conductor run`)")
        return self._guide_state()

    def guide_action(self, q, b) -> dict:
        """The first-time guide: start, skip or stop it, the guided server made, or a hint seen."""
        from . import guide
        if self.hub.is_single:
            raise ApiError(400, "the guide needs the full Craft Conductor (not `craft-conductor run`)")
        try:
            guide.act(self.hub, str(b.get("action", "")), str(b.get("hint", "")))
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        return self._guide_state()

    # ------------------------------------- start with Windows (the Schedule page, roadmap 45)
    def autostart_status(self, q, b) -> dict:
        from . import autostart
        return {"supported": autostart.supported(), "on": autostart.enabled()}

    def set_autostart(self, q, b) -> dict:
        from . import autostart
        if not autostart.supported():
            raise ApiError(400, "starting with Windows is only for the Windows download of Craft Conductor")
        try:
            on = autostart.set_enabled(b.get("on") is True)
        except OSError as e:
            raise ApiError(500, f"Windows didn't allow it: {e}") from None
        return {"supported": True, "on": on}

    def browser(self):
        from .browse import Browser
        return Browser(self.hub.http, self.hub.curseforge_key() if not self.hub.is_single else
                       os.environ.get("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", ""))

    # ------------------------------------------------ try before you buy
    def check_mods(self, q, b) -> dict:
        """The instant check: builds for this version, required mods, declared conflicts."""
        from . import trial
        from .loaders import LOADERS
        loader = str(b.get("loader", ""))
        if loader not in LOADERS or not LOADERS[loader].mod_loaders:
            raise ApiError(400, "that server type doesn't run mods")
        mods = b.get("mods") if isinstance(b.get("mods"), list) else []  # (anything else sent: none)
        mods = [str(x) for x in mods if re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", str(x))]
        minecraft = str(b.get("minecraft") or "") or None
        provider = ModrinthProvider(self.hub.http)
        channels = {m: early_channel(b, m) for m in mods if early_channel(b, m)}
        return run_check(self.hub, b, lambda progress: trial.check(provider, LOADERS[loader].mod_loaders, minecraft, mods,
                                                                    progress=progress, channels=channels))

    def setup_versions(self, q, b) -> dict:
        """Every build of a mod for the server type picked on the setup page (Change version)."""
        from .loaders import LOADERS
        loader = str(q.get("loader", ""))
        if loader not in LOADERS or not LOADERS[loader].mod_loaders:
            raise ApiError(400, "that server type doesn't run mods")
        providers = {"modrinth": ModrinthProvider(self.hub.http), "curseforge": CurseForgeProvider(self.hub.http, self.curseforge_key_now())}
        minecraft = str(q.get("minecraft") or "") or None
        return list_builds(providers, str(q.get("key", "")), LOADERS[loader].mod_loaders, minecraft)

    def setup_filecheck(self, q, b) -> dict:
        """Will the setup page's mods start (filecheck.py), on the server and on players' computers,
        with fixes: in the background (poll GET /api/hub/mods/check?id=...). Create my server
        waits until the same choices check out."""
        from . import filecheck
        try:
            spec = setupmod.SetupSpec.from_dict({**b, "accept_eula": True})
        except ConfigError as e:
            raise ApiError(400, str(e)) from None
        fingerprint = filecheck.setup_fingerprint(spec)

        def work(progress):
            result = filecheck.for_setup(self.hub, spec, progress)
            checked = self.hub.setup_checks
            if len(checked) >= 20:
                checked.clear()
            checked[fingerprint] = result
            return result
        return run_check(self.hub, {"background": True}, work)

    def check_status(self, q, b) -> dict:
        job = self.hub.checks.get(q.get("id", ""))
        subject = b.get("__subject") or access.OWNER_SUBJECT
        if job is not None and not subject.is_owner and getattr(job, "who", "owner") != subject.key:
            job = None   # (someone else's check: as if it weren't there)
        if job is None:
            raise ApiError(404, "that check isn't running any more")
        return job.to_dict()

    def start_trial(self, q, b) -> dict:
        """A test boot of a set of mods, in a throwaway server; ``bisect`` finds culprits."""
        from . import trial
        if any(t.state == "running" for t in self.hub.trials.values()):
            raise ApiError(409, "a test is already running; wait for it or stop it")
        sid = b.get("server")
        if sid:  # the mods of an existing server
            d = self.hub.get(str(sid))
            if d is None:
                raise ApiError(404, "no such server")
            cfg = d.m.config
            loader = cfg.server.loader
            minecraft = d.m.lock.minecraft or cfg.server.minecraft
            mods = [ModSpec(s.source, s.id, channel=s.channel) for s in cfg.mods]
        else:
            loader = str(b.get("loader", ""))
            minecraft = str(b.get("minecraft") or "latest")
            items = b.get("mods") or []
            if not isinstance(items, list) or len(items) > 200:
                raise ApiError(400, "pick up to 200 mods")
            mods = []
            for item in items:
                source, _, mod_id = str(item).partition(":") if ":" in str(item) else ("modrinth", "", str(item))
                if source not in configmod.MOD_SOURCES or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", mod_id):
                    raise ApiError(400, f"{item!r} isn't a mod id")
                mods.append(ModSpec(source, mod_id, channel=early_channel(b, str(item))))
        if loader not in configmod.LOADERS or loader == "vanilla" and mods:
            raise ApiError(400, "pick a server type that runs mods")
        t = trial.Trial(self.hub, loader, minecraft, mods, bisect=bool(b.get("bisect")))
        self.hub.trials = {k: v for k, v in self.hub.trials.items() if v.state == "running"}  # forget old ones
        self.hub.trials[t.id] = t.start()
        return {"ok": True, "id": t.id}

    def trial_status(self, q, b) -> dict:
        t = self.hub.trials.get(q.get("id", ""))
        if t is None:
            raise ApiError(404, "that test isn't running any more")
        return t.to_dict(int(q.get("since", 0) or 0))

    def cancel_trial(self, q, b) -> dict:
        t = self.hub.trials.get(str(b.get("id", "")))
        if t is None:
            raise ApiError(404, "that test isn't running any more")
        t.cancel.set()
        return {"ok": True}

    # ------------------------------------------- router port forwarding
    def set_upnp(self, q, b) -> dict:
        """Switch automatic port forwarding on or off (``refresh`` re-checks it)."""
        if self.hub.is_single:
            raise ApiError(400, "automatic port forwarding needs the full Craft Conductor (not `craft-conductor run`)")
        enabled = b.get("enabled")
        if enabled is not None and not isinstance(enabled, bool):
            raise ApiError(400, "enabled must be true or false")
        self._upnp_consent(enabled, b)
        status = self.hub.upnp_sync(enabled)
        if status["enabled"]:
            self.hub.whitelist_when_reachable("Router (UPnP) opens its port")
        log.info("automatic port forwarding %s", "on" if status["enabled"] else "off")
        return status

    def _upnp_consent(self, enabled: bool | None, b: dict) -> None:
        """Opening the router is the owner's decision, made knowing what it means: switching it on
        needs ``accept`` (the page asks first, showing upnp.EXPOSURE_WARNING)."""
        from .upnp import EXPOSURE_WARNING
        if enabled is True and not self.hub.upnp_settings()["enabled"] and b.get("accept") is not True:
            raise ApiError(400, f"confirm first: {EXPOSURE_WARNING}")

    # ---------------------------------------------------- map previews
    def start_preview(self, q, b) -> dict:
        """A map of a seed with these mods: a throwaway server makes the world (see preview.py)."""
        from . import preview
        self._previews_idle()
        loader, mods = self._preview_mods(b)
        try:
            radius = int(b.get("radius", 256))
            p = preview.Preview(self.hub, loader, str(b.get("minecraft") or "latest"), mods, str(b.get("seed") or ""),
                                str(b.get("level_type") or "minecraft:normal"), bool(b.get("structures", True)), radius)
        except (TypeError, ValueError) as e:
            raise ApiError(400, str(e) or "check the map settings") from None
        keep = {k: v for k, v in self.hub.previews.items() if v.state == "done"}
        self.hub.previews = {**dict(list(keep.items())[-preview.KEEP:]), p.id: p.start()}
        return {"ok": True, "id": p.id, "seed": p.seed}

    @staticmethod
    def _preview_mods(b) -> tuple[str, list[ModSpec]]:
        """A map preview's server type and mods, from the page: ``mods`` ("slug" or "source:id"),
        ``channels`` (early builds allowed) and ``datapacks`` (the mods to use as their datapack)."""
        loader = str(b.get("loader", ""))
        if loader not in configmod.LOADERS:
            raise ApiError(400, "pick a server type")
        items, datapacks = b.get("mods") or [], b.get("datapacks") or []
        if not isinstance(items, list) or len(items) > 200 or not isinstance(datapacks, list):
            raise ApiError(400, "pick up to 200 mods")
        mods = []
        for item in items:
            source, _, mod_id = str(item).partition(":") if ":" in str(item) else ("modrinth", "", str(item))
            if source not in configmod.MOD_SOURCES or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", mod_id):
                raise ApiError(400, f"{item!r} isn't a mod id")
            mods.append(ModSpec(source, mod_id, channel=early_channel(b, str(item)),
                                datapack=source == "modrinth" and str(item) in datapacks))
        if loader == "vanilla" and mods:
            raise ApiError(400, "pick a server type that runs mods")
        return loader, mods

    def _previews_idle(self) -> None:
        if any(p.state == "running" for p in self.hub.previews.values()) or \
                (self.hub.gallery is not None and self.hub.gallery.state == "running"):
            raise ApiError(409, "a map is already being made; wait for it or stop it")
        if any(t.state == "running" for t in self.hub.trials.values()):
            raise ApiError(409, "a mod test is running; try again when it's finished")

    def start_gallery(self, q, b) -> dict:
        """Maps of several random seeds side by side (see preview.Gallery)."""
        from . import preview
        self._previews_idle()
        loader, mods = self._preview_mods(b)
        count = b.get("count", preview.GALLERY_MAX)
        if not isinstance(count, int) or isinstance(count, bool):
            raise ApiError(400, f"compare 2 to {preview.GALLERY_MAX} seeds")
        try:
            g = preview.Gallery(self.hub, count, loader=loader, minecraft=str(b.get("minecraft") or "latest"), mods=mods,
                                level_type=str(b.get("level_type") or "minecraft:normal"),
                                structures=bool(b.get("structures", True)), radius=int(b.get("radius", 128)))
        except (TypeError, ValueError) as e:
            raise ApiError(400, str(e) or "check the map settings") from None
        self.hub.previews = {k: v for k, v in self.hub.previews.items() if v.state == "done"}
        self.hub.gallery = g.start()
        return {"ok": True, "id": g.id}

    def gallery_status(self, q, b) -> dict:
        g = self.hub.gallery
        if g is None or g.id != str(q.get("id", "")):
            raise ApiError(404, "that seed gallery isn't here any more")
        return g.to_dict()

    def cancel_gallery(self, q, b) -> dict:
        g = self.hub.gallery
        if g is None or g.id != str(b.get("id", "")):
            raise ApiError(404, "that seed gallery isn't here any more")
        g.cancel.set()
        return {"ok": True}

    def _preview(self, preview_id) -> object:
        p = self.hub.previews.get(str(preview_id or ""))
        if p is None:
            raise ApiError(404, "that map isn't here any more")
        return p

    def preview_status(self, q, b) -> dict:
        return self._preview(q.get("id")).to_dict()

    def preview_map(self, q, b) -> bytes:
        from . import preview
        try:
            return preview.image(self.hub, q.get("id", ""))
        except preview.PreviewError as e:
            raise ApiError(404, str(e)) from None

    # (the last previewed world, to move around, zoom out and grow)
    def _map(self, map_id):
        session = self.hub.map_session
        if session is None or session.id != str(map_id or ""):
            raise ApiError(404, "this map's world is gone (a newer preview replaced it); preview it again to explore it")
        return session

    @staticmethod
    def _ints(q, *names, limit=30_000_000) -> list[int]:
        try:
            values = [int(q.get(n, "")) for n in names]
        except (TypeError, ValueError):
            raise ApiError(400, "whole numbers, please") from None
        if any(abs(v) > limit for v in values):
            raise ApiError(400, "that's outside the world")
        return values

    def map_info(self, q, b) -> dict:
        return self._map(q.get("id")).to_dict()

    def map_tile(self, q, b) -> bytes:
        from . import preview
        session = self._map(q.get("id"))
        scale, tx, tz = self._ints(q, "s", "x", "z", limit=200_000)
        try:
            return preview.tile(session.surfaces, scale, tx, tz)
        except preview.PreviewError as e:
            raise ApiError(400, str(e)) from None

    def map_biome(self, q, b) -> dict:
        session = self._map(q.get("id"))
        x, z = self._ints(q, "x", "z")
        c = session.surfaces.chunk(x >> 4, z >> 4)
        return {"biome": c.biome if c else "", "made": c is not None}

    def map_poi(self, q, b) -> dict:
        """A map's points of interest (its landmarks): apart from the map, which starts clean, and
        asked for only when the page shows them. The explorable world's, with the land made since;
        an older map's, as they were when it was drawn."""
        map_id = str(q.get("id") or "")
        session = self.hub.map_session
        if session is not None and session.id == map_id:
            return {"landmarks": session.landmarks(), "version": session.version}
        p = self._preview(map_id)
        if p.state != "done" or p.landmarks is None:
            raise ApiError(404, "this map's points of interest couldn't be read")
        return {"landmarks": p.landmarks, "version": 0}

    def map_explore(self, q, b) -> dict:
        from . import preview
        session = self._map(b.get("id"))
        x, z, radius = self._ints(b, "x", "z", "radius")
        if any(p.state == "running" for p in self.hub.previews.values()):
            raise ApiError(409, "a map is being made; wait for it")
        try:
            return session.explore(x, z, radius)
        except preview.PreviewError as e:
            raise ApiError(409 if "already" in str(e) else 400, str(e)) from None

    def firewall_rules(self, q, b) -> dict:
        """The Windows Firewall rules Craft Conductor made for a server's port, for the question asked when it is
        deleted: none when another server here uses the same port. Reads only (no administrator rights)."""
        from . import firewall
        if q.get("available") == "1":  # (whether Craft Conductor settings shows its Windows Firewall card: no read)
            return {"available": firewall.available()}
        if q.get("all") == "1":  # every rule Craft Conductor made on this computer (by any copy of it)
            return {"available": firewall.available(), "rules": firewall.own_rules(firewall.read(fresh=True)) if firewall.available() else []}
        if q.get("share") == "1":  # the friends' download, once nothing shares it any more
            if not firewall.available() or self.hub.share is not None:
                return {"rules": []}
            port = int(self.hub.share_settings()["port"])
            if port in self.hub.ports():
                return {"rules": []}
            return {"rules": firewall.own_rules(firewall.read(fresh=True), port)}
        sid = str(q.get("id", ""))
        if not firewall.available() or sid not in self.hub.daemons:
            return {"rules": []}
        from .reach import geyser_ports
        server_dir = self.hub.daemons[sid].m.server_dir
        try:
            port = int(read_properties(server_dir / "server.properties").get("server-port", "25565"))
        except ValueError:
            return {"rules": []}
        others = self.hub.taken_ports(exclude=sid)  # (a port another server here uses keeps its rule)
        state = firewall.read(fresh=True)
        mine = [port] + [p for p, _ in geyser_ports(server_dir)]
        return {"rules": [r for p in dict.fromkeys(mine) if p not in others
                          for r in firewall.own_rules(state, p)]}

    def server_copies(self, q, b) -> dict:
        """Where there are copies of a server's backups, which stay when it's deleted: said before that (#761)."""
        from .cloud import CloudError
        d = self.hub.daemons.get(str(q.get("id", "")))
        if d is None:
            return {"places": []}
        cfg, places = d.m.config, []
        try:
            if cfg.backups.copy_to is not None and (there := backup.copied_to(cfg.backups.copy_to, cfg.root)):
                places.append(str(there))
        except OSError:  # (the drive isn't plugged in, say)
            pass
        try:
            if cfg.backups.cloud and self.hub.cloud.connected() and self.hub.cloud.backups(cfg.root):
                places.append(self.hub.cloud.label())
        except (CloudError, OSError):
            pass
        return {"places": places}

    def firewall_remove(self, q, b) -> dict:
        """Delete Craft Conductor's own firewall rules (by name). Only rules that exist now, in Craft
        Conductor's group, are ever removed; Windows asks the person at this computer for permission."""
        from . import firewall
        # (only from a browser on this computer, and never a paired phone: LOCAL_ONLY, and not among DEVICE_POSTS;
        # Windows' administrator prompt shows on this computer)
        asked = b.get("names")
        if not isinstance(asked, list) or not asked or not all(isinstance(x, str) for x in asked):
            raise ApiError(400, "which rules?")
        ours = {r["name"] for r in firewall.own_rules(firewall.read(fresh=True))}
        names = [x for x in dict.fromkeys(asked) if x in ours]
        if not names:
            return {"ok": True, "removed": [], "message": "Those rules aren't there any more"}
        try:
            firewall.remove(names)
        except firewall.FirewallError as e:
            raise ApiError(400, str(e)) from None
        return {"ok": True, "removed": names, "message": "Removed from Windows Firewall: " + "; ".join(names)}

    def map_stop(self, q, b) -> dict:
        session = self._map(b.get("id"))
        session.cancel.set()
        return {"ok": True}

    def cancel_preview(self, q, b) -> dict:
        self._preview(b.get("id")).cancel.set()
        return {"ok": True}

    # ---------------------------------------------------- remote access
    def _addresses(self) -> list[dict]:
        """Addresses a phone might reach this computer at: the home network, a Tailscale
        network (private and encrypted, works away from home), and an address you set."""
        from .cli import lan_ip
        out = []
        lan = lan_ip()
        if lan:
            out.append({"label": f"Home network ({lan})", "host": lan, "kind": "lan"})
        from . import tailscale
        st = tailscale.status(self._tailscale_port())
        if st["serving"] and st["name"]:  # (HTTPS with a real certificate: the phone app works there; listed first)
            self._allow_host(st["name"])  # (Serve may have been on already, from before: the address must open)
            name = st["name"]
            out.insert(0, {"label": f"Tailscale, secure ({name}): for the phone app", "host": name, "kind": "tailscale-https"})
        ts = tailscale_ip()
        if ts:
            out.append({"label": f"Tailscale ({ts}), works away from home", "host": ts, "kind": "tailscale"})
        custom = (self.hub.share_settings().get("address") or "").strip("[]")
        if custom and custom not in {a["host"] for a in out}:
            out.append({"label": f"Your address ({custom})", "host": custom, "kind": "custom"})
        return out

    # ------------------------------------------------------ mod conflict memory
    def conflicts_info(self, q, b) -> dict:
        from . import conflicts
        return {"enabled": self.hub.share_conflicts(), "available": bool(conflicts.relay_url()) and not self.hub.is_single,
                "relay": conflicts.relay_url()}

    def save_conflicts(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "sharing mod conflicts needs `craft-conductor start` (the server list)")
        self.hub.set_share_conflicts(b.get("enabled") is True)
        log.info("sharing mod conflicts anonymously: %s", "on" if b.get("enabled") is True else "off")
        return {"ok": True, **self.conflicts_info(q, b)}

    # ---------------------------------------- fingerprint and face sign-in (passkeys)
    def passkey_list(self, q, b) -> dict:
        auth = self.web.auth
        return {"passkeys": self.web.passkeys.list(), "allowed": not (auth.default or auth.temporary or auth.managed)}

    def _passkey_rp(self, handler_rp) -> tuple[str, set[str]]:
        auth = self.web.auth
        if auth.default or auth.temporary:
            raise ApiError(400, "choose your own password first (Sign-in above)")
        if auth.managed:
            raise ApiError(400, "the password is set in craft-conductor.toml, so fingerprint and face sign-in isn't available")
        return handler_rp

    def passkey_options(self, q, b) -> dict:
        rp_id, _ = self._passkey_rp(b["__rp"])
        return self.web.passkeys.creation_options(rp_id)

    def passkey_add(self, q, b) -> dict:
        rp_id, origins = self._passkey_rp(b["__rp"])
        added = self.web.passkeys.add(rp_id, origins, str(b.get("client_data", "")), str(b.get("attestation", "")),
                                      str(b.get("name", "")))
        log.info("added the passkey %s (fingerprint or face sign-in at %s)", added["name"], rp_id)
        return {"ok": True, "passkey": added, "passkeys": self.web.passkeys.list()}

    def passkey_remove(self, q, b) -> dict:
        if not self.web.passkeys.remove(str(b.get("id", ""))):
            raise ApiError(404, "no such passkey")
        log.info("removed a passkey")
        return {"ok": True, "passkeys": self.web.passkeys.list()}

    def remote_info(self, q, b) -> dict:
        auth = self.web.auth
        return {"available": not self.hub.is_single, "network_access": self.web.remote_on(),
                "configured": self.hub.web.host not in ("127.0.0.1", "localhost", "::1"),
                "running_on_network": self.web.host not in ("127.0.0.1", "localhost", "::1"),
                "ways_in": [] if self.hub.is_single else self.web.doors.ways_in(),
                "strong": self.web.remote_ok(), "mode": auth.mode, "rules": webauth.STRONG_RULES,
                "port": self.web.httpd.server_address[1] if self.web.httpd else self.web.port,
                "tls": self.web.tls, "tls_cert": self.hub.web.tls_cert, "tls_key": self.hub.web.tls_key,
                "addresses": self._addresses(), "devices": self.web.devices.list(), "people": self.web.users.list(time.time())}

    def save_tls(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "set [web] tls_cert and tls_key in craft-conductor.toml for `craft-conductor run`")
        cert, key = str(b.get("cert", "")).strip(), str(b.get("key", "")).strip()
        if bool(cert) != bool(key):
            raise ApiError(400, "give both the certificate file and its key file (or neither)")
        if cert:
            import ssl
            for p in (cert, key):
                if not Path(p).is_file():
                    raise ApiError(400, f"{p} doesn't exist")
            try:
                ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key)
            except (OSError, ssl.SSLError) as e:
                raise ApiError(400, f"that certificate and key don't work together ({e})") from None
        self.hub.save_web(tls_cert=cert, tls_key=key)
        log.info("HTTPS for the control panel %s (applies when Craft Conductor restarts)", "set up" if cert else "turned off")
        return {"ok": True, "restart_needed": True}

    def pair_device(self, q, b) -> dict:
        """A one-time code, as a QR code, for a phone to scan (five minutes, once)."""
        from . import qr
        if self.hub.is_single:
            raise ApiError(400, "phone pairing needs `craft-conductor start` (the server list)")
        if not self.web.remote_ok():
            raise ApiError(400, "first set a strong password (" + webauth.STRONG_RULES + ")")
        person = self.web.users.get(str(b.get("user", "")))
        if person is None or not person.get("password"):
            raise ApiError(400, "pick the person whose phone this is (someone who has signed in with their invite)")
        base, secure = self._link_base(str(b.get("host", "")), phone=True)
        code = self.web.devices.new_code(time.time(), person["id"])
        url = f"{base}#pair={code}"
        log.info("made a pairing code for a phone of %s (valid for five minutes)", person.get("name"))
        return {"url": url, "qr": qr.svg(url), "code": code, "secure": secure, "expires_in": webauth.PAIR_SECONDS}

    def _link_base(self, host: str, phone: bool = False) -> tuple[str, bool]:
        """This panel's address at ``host`` (one of those Remote access lists), for a link to open elsewhere."""
        addresses = {a["host"]: a for a in self._addresses()}
        if host not in addresses:
            raise ApiError(400, "pick one of the addresses listed")
        secure = addresses[host]["kind"] == "tailscale-https"  # (Tailscale passes it on: no network access needed)
        if not secure and (not self.web.remote_on() or self.web.host in ("127.0.0.1", "localhost", "::1")):
            raise ApiError(400, "turn on access from other devices first (and restart Craft Conductor), so the phone can reach this computer"
                           if phone else "turn on access from other devices first (and restart Craft Conductor), so they can reach this computer")
        port = self.web.httpd.server_address[1] if self.web.httpd else self.web.port
        shown = f"[{host}]" if ":" in host else host
        return (f"https://{host}/" if secure else f"{'https' if self.web.tls else 'http'}://{shown}:{port}/"), secure

    def cancel_pairing(self, q, b) -> dict:
        n = self.web.devices.cancel_codes()
        if n:
            log.info("cancelled %d pairing code(s) that weren't used", n)
        return {"ok": True, "cancelled": n}

    def remove_device(self, q, b) -> dict:
        which = b.get("id")
        phones = [d for d in self.web.devices.list() if which == "all" or d["id"] == str(which or "")]
        n = self.web.devices.remove(None if which == "all" else str(which or ""))
        if not n:
            raise ApiError(404, "no such phone")
        self.hub.push.phones_signed_out(phones)
        log.info("removed %d paired phone(s)", n)
        return {"ok": True, "devices": self.web.devices.list()}

    # --------------------------------------------------------- people (invited to the control panel)
    def _grants(self, raw, had=None) -> dict[str, frozenset[str]]:
        """Grants from the invite and edit forms: {server id: [permission, ...]}, servers on the list (one that can't be
        read is there too). ``had``: what they may do now. A server of theirs that isn't on the list just now (its folder
        is away) stays as it is, unless the form names it (#713)."""
        if not isinstance(raw, dict):
            raise ApiError(400, "grants must be an object")
        had, listed = had or {}, {s["id"] for s in self.hub.summary()}
        out = {sid: frozenset(caps) for sid, caps in had.items() if sid not in listed}
        for sid, caps in raw.items():
            if str(sid) not in listed and str(sid) not in had:
                raise ApiError(400, f"there's no server {sid!r}")
            try:
                out[str(sid)] = access.normalize(access.valid_caps(caps))
            except ValueError as e:
                raise ApiError(400, str(e)) from None
        return {sid: caps for sid, caps in out.items() if caps}

    def people(self, q, b) -> dict:
        names = {s["id"]: s["name"] for s in self.hub.summary()}
        return {"people": self.web.users.list(time.time()), "devices": self.web.devices.list(),
                "servers": [{"id": sid, "name": name} for sid, name in names.items()],
                "catalog": access.catalog(), "invite_hours": usersmod.INVITE_SECONDS // 3600,
                "addresses": self._addresses(), "available": not self.hub.is_single}

    def _invite_link(self, host: str, token: str) -> dict:
        from . import qr
        base, secure = self._link_base(host)
        url = f"{base}#invite={token}"
        return {"url": url, "qr": qr.svg(url), "secure": secure, "expires_in": usersmod.INVITE_SECONDS}

    def invite_person(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "inviting people needs `craft-conductor start` (the server list)")
        if not self.web.remote_ok():
            raise ApiError(400, "first set a strong password (" + webauth.STRONG_RULES + ")")
        grants = self._grants(b.get("grants"))
        if not grants:
            raise ApiError(400, "pick at least one server for them")
        host = str(b.get("host", ""))
        self._link_base(host)  # (before making anyone: the link must be able to work)
        try:
            token, person = self.web.users.invite(b.get("name"), grants, time.time())
        except usersmod.UserError as e:
            raise ApiError(400, str(e)) from None
        log.info("invited %s to the control panel (%s)", person["name"],
                 "; ".join(f"{sid}: {', '.join(sorted(c))}" for sid, c in grants.items()))
        return {"ok": True, "person": person["id"], **self._invite_link(host, token), "people": self.web.users.list(time.time())}

    def update_person(self, q, b) -> dict:
        had = next((p["grants"] for p in self.web.users.list(time.time()) if p["id"] == b.get("id")), None)
        grants = self._grants(b["grants"], had) if "grants" in b else None
        try:
            person = self.web.users.update(str(b.get("id", "")), name=b.get("name"), grants=grants)
        except usersmod.UserError as e:
            raise ApiError(404, str(e)) from None
        if grants is not None:
            log.info("changed what %s may do (%s)", person["name"],
                     "; ".join(f"{sid}: {', '.join(sorted(c))}" for sid, c in grants.items()) or "nothing")
        return {"ok": True, "people": self.web.users.list(time.time())}

    def remove_person(self, q, b) -> dict:
        try:
            person = self.web.users.remove(str(b.get("id", "")))
        except usersmod.UserError as e:
            raise ApiError(404, str(e)) from None
        self.web.sign_out_person(person["id"])
        self.hub.push.forget_person(f"user:{person['id']}")
        log.info("removed %s from the control panel (signed out everywhere)", person.get("name"))
        return {"ok": True, "people": self.web.users.list(time.time()), "devices": self.web.devices.list()}

    def new_person_link(self, q, b) -> dict:
        """A new one-time link (a forgotten password, or the first one expired): the old password,
        sessions and phones stop working now."""
        host = str(b.get("host", ""))
        self._link_base(host)
        try:
            token = self.web.users.new_link(str(b.get("id", "")), time.time())
        except usersmod.UserError as e:
            raise ApiError(404, str(e)) from None
        self.web.sign_out_person(str(b.get("id", "")))
        log.info("made a new sign-in link for %s", (self.web.users.get(str(b.get("id", ""))) or {}).get("name"))
        return {"ok": True, **self._invite_link(host, token), "people": self.web.users.list(time.time())}

    def cancel_person_link(self, q, b) -> dict:
        try:
            self.web.users.cancel_link(str(b.get("id", "")))
        except usersmod.UserError as e:
            raise ApiError(404, str(e)) from None
        return {"ok": True, "people": self.web.users.list(time.time())}

    # --------------------------------------------------------- an invited person's own sign-in
    @staticmethod
    def _person(b) -> access.Subject:
        subject = b.get("__subject")
        if not isinstance(subject, access.Subject) or subject.is_owner:
            raise ApiError(400, "this is for invited people; the owner's sign-in is in Craft Conductor settings → Sign-in")
        return subject

    def account(self, q, b) -> dict:
        subject = b.get("__subject")
        if not isinstance(subject, access.Subject) or subject.is_owner:
            return {"owner": True}
        u = self.web.users.get(subject.user_id) or {}
        return {"owner": False, "name": u.get("name"), "username": u.get("username"),
                "passkeys": self.web.passkeys.list(owner=subject.key), "rules": webauth.STRONG_RULES,
                "devices": [d for d in self.web.devices.list() if d.get("user_id") == subject.user_id]}

    def account_password(self, subject: access.Subject, b: dict) -> str:
        """Change one's own password: their other sessions, and their phones, are signed out."""
        self._person({"__subject": subject})
        try:
            u = self.web.users.set_password(subject.user_id, str(b.get("current", "")), str(b.get("new", "")))
        except usersmod.UserError as e:
            raise ApiError(400, str(e)) from None
        self.web.sign_out_person(subject.user_id)
        log.info("%s changed their password", u.get("name"))
        with self.web.lock:
            return self.web._new_session(time.time(), subject.key, u.get("epoch", 0))

    def account_passkey_options(self, q, b) -> dict:
        subject = self._person(b)
        rp_id, _ = b["__rp"]
        return self.web.passkeys.creation_options(rp_id, owner=subject.key, display=subject.name)

    def account_passkey_add(self, q, b) -> dict:
        subject = self._person(b)
        rp_id, origins = b["__rp"]
        try:
            added = self.web.passkeys.add(rp_id, origins, str(b.get("client_data", "")), str(b.get("attestation", "")),
                                          str(b.get("name", "")), owner=subject.key)
        except passkeys.PasskeyError as e:
            raise ApiError(400, str(e)) from None
        log.info("%s added the passkey %s", subject.name, added["name"])
        return {"ok": True, "passkey": added, "passkeys": self.web.passkeys.list(owner=subject.key)}

    def account_passkey_remove(self, q, b) -> dict:
        subject = self._person(b)
        if not self.web.passkeys.remove(str(b.get("id", "")), owner=subject.key):
            raise ApiError(404, "no such passkey")
        return {"ok": True, "passkeys": self.web.passkeys.list(owner=subject.key)}

    def delete_server(self, q, b) -> dict:
        sid = str(b.get("id", ""))
        message = self.hub.delete(sid, erase := b.get("delete_files") is True)
        if not erase and not b["__subject"].is_owner:  # (where the owner's folders are isn't said to others)
            message = "removed from the list; its files stay where they are"
        if self.web.users.forget_server(sid):
            log.info("nobody has a grant for %s any more (it was deleted)", sid)
        return {"ok": True, "message": message}

    # --------------------------------------------------------- Discord
    def _discord(self):
        if self.hub.is_single:
            raise ApiError(400, "posting to Discord needs `craft-conductor start` (the server list)")
        bot = self.hub.discord()
        if bot is None:
            raise ApiError(400, "set up the Discord bot first")
        return bot

    def discord_info(self, q, b) -> dict:
        from .discord import DEVELOPER_PORTAL, Discord
        s = self.hub.discord_settings() if not self.hub.is_single else {"set": False, "bot": None}
        return {**s, "portal": DEVELOPER_PORTAL,
                "invite_url": Discord.invite_url(s["bot"]["id"]) if s.get("bot") else None,
                "whitelist": self.hub.discord_whitelist() if not self.hub.is_single else None}

    def discord_whitelist(self, q, b) -> dict:
        """Whitelist through Discord: on or off, ask first or let them in, and an optional role."""
        self._discord()
        try:
            self.hub.set_discord_whitelist(b.get("enabled") is True, str(b.get("mode", "ask")), str(b.get("role", "")))
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        return {"ok": True, "whitelist": self.hub.discord_whitelist()}

    def save_discord(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "posting to Discord needs `craft-conductor start` (the server list)")
        if b.get("token") != "" and not str(b.get("token") or "").strip():  # ("" is Disconnect: nothing else removes the bot)
            raise ApiError(400, "paste the bot token first")
        bot = self.hub.save_discord_token(str(b["token"]))
        return self.discord_info(q, b) | {"ok": True, "bot": bot}

    def use_public_ip(self, q, b) -> dict:
        """Find this network's public address and use it for friends' invite links."""
        if self.hub.is_single:
            raise ApiError(400, "friend downloads need `craft-conductor start` (the server list)")
        ip = self.hub.public_ip()
        self.hub.save_share(self.hub.share_settings()["port"], ip)
        log.info("friends outside your network now use %s", ip)
        return {"ok": True, "ip": ip, "share": self.hub.share_status()}

    def curseforge_info(self, q, b) -> dict:
        from .mods.curseforge import bundled_key
        key = self.curseforge_key_now()
        own = bool(key) and key != bundled_key()
        return {"set": bool(key), "own": own, "builtin": bool(bundled_key())}

    def curseforge_key_now(self) -> str:
        return self.hub.curseforge_key() if not self.hub.is_single else os.environ.get("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", "")

    def save_curseforge(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "set [curseforge] api_key in craft-conductor.toml for a server run with `craft-conductor run`")
        if b.get("key") != "" and not str(b.get("key") or "").strip():  # ("" is Remove, as above)
            raise ApiError(400, "paste your CurseForge API key first")
        self.hub.save_curseforge_key(str(b["key"]))
        log.info("CurseForge API key %s", "saved" if b.get("key") else "removed")
        return {"ok": True, "set": bool(self.hub.curseforge_key())}

    def quit(self, q, b) -> dict:
        """Close craft-conductor (stopping every server), for when there's no window to close."""
        if self.hub.is_single:
            raise ApiError(400, "this Craft Conductor was started with `craft-conductor run`; stop it where it runs")
        if (m := self.hub.moving()) and m.get("running"):
            raise ApiError(409, "Craft Conductor is moving its files to another folder: quit when it's done")
        log.info("quitting (asked from the web UI)")
        threading.Timer(0.5, self.hub.stop_requested.set).start()  # after this reply is sent
        return {"ok": True}

    # ------------------------------------------- Uninstall Craft Conductor… (roadmap 38)
    # Owner only, only from a browser on this computer (LOCAL_ONLY), the password typed again; the
    # request carries only the tick boxes: every path comes from uninstall.py's inventory.
    UNINSTALL_TICKS = ("servers", "backups", "exports", "games", "keep_lockbox_key")
    UNINSTALL_SHOWN = 8           # paths listed for each part
    UNINSTALL_STOP_GRACE = 30.0   # seconds a server is given to stop, besides the minute's warning and its stop_timeout
    UNINSTALL_STOP_UNANSWERED = uninstall.STOP_UNANSWERED  # (a server elsewhere whose stop request nothing takes)
    UNINSTALL_EXIT_AFTER = 30.0   # seconds Craft Conductor waits for the page to take the report before it closes anyway
    #   (the Windows program file is deleted by a command that waits a minute or so for Craft Conductor to close)

    def _uninstall_choices(self, given: dict, query: bool) -> uninstall.Choices:
        """The tick boxes, and nothing else: a box is on only when it says so plainly."""
        ticks = {}
        for key in self.UNINSTALL_TICKS:
            value = given.get(key, False)
            if query and value in ("1", "true", "0", "false", ""):
                value = value in ("1", "true")
            if not isinstance(value, bool):
                raise ApiError(400, f"{key} is a tick box: true or false")
            ticks[key] = value
        return uninstall.Choices(**ticks)

    def _uninstall_runner(self) -> uninstall.Runner:
        return self.uninstall_runner if self.uninstall_runner is not None else uninstall.SystemRunner()

    def _uninstall_parts(self, choices: uninstall.Choices, runner: uninstall.Runner,
                         looked: uninstall.Looked | None = None) -> list[uninstall.Part]:
        return uninstall.plan(self.hub.home, choices, env=self.uninstall_env, runner=runner, looked=looked)

    def _running_servers(self) -> list[dict]:
        """The servers running now, and how many players are on each (asked about first). ``left``: its Minecraft was
        left running from before, and how many are on isn't known (None: there may be some, #609)."""
        out = []
        for sid, d in list(self.hub.daemons.items()):
            if d.proc is not None and d.proc.running:
                out.append({"id": sid, "name": server_name(read_properties(d.m.server_dir / "server.properties"), sid),
                            "players": len(d.players)})
        # (and the ones another Craft Conductor window or `craft-conductor run` looks after: stopped too, or kept)
        seen = {s["id"] for s in out}
        for sid, root in uninstall.servers_of(self.hub.home).items():
            if sid in seen:
                continue
            left = uninstall.left_running(root) is not None
            if left or uninstall.run_elsewhere(root, os.getpid()):
                online = None if left else (uninstall.server_status(root) or {}).get("online")
                out.append({"id": sid, "name": server_name(read_properties(uninstall.game_dir(root) / "server.properties"), sid),
                            "players": None if left else int(online or 0), **({"left": True} if left else {})})
        return out

    @staticmethod
    def _uninstall_words(q: dict) -> dict[str, str]:
        """The page's translations (?lang=de), for what the uninstaller says and the report it saves (#602)."""
        from . import cloud
        lang = q.pop("lang", "")
        return cloud.page_words(lang) if lang in LANGUAGES else {}

    def uninstall_plan(self, q, b) -> dict:
        """What Uninstall would do with these tick boxes (?servers=1...): uninstall.plan, as the command shows it,
        in the page's language."""
        if self.hub.is_single:
            raise ApiError(400, "this Craft Conductor was started with `craft-conductor run`: remove it with "
                                "`craft-conductor uninstall` where it runs")
        words = self._uninstall_words(q)
        if set(q) - set(self.UNINSTALL_TICKS):
            raise ApiError(400, "only the tick boxes can be sent")
        choices = self._uninstall_choices(q, query=True)
        parts = self._uninstall_parts(choices, self._uninstall_runner(), self._uninstall_looked)
        servers, worlds = uninstall.what_goes(self.hub.home, self.uninstall_env, choices, self._uninstall_looked)
        shown = self.UNINSTALL_SHOWN
        return {
            "choices": dataclasses.asdict(choices),
            "parts": [{"key": p.key, "label": uninstall.said(p.label, words), "present": p.present, "kept": p.kept,
                       "action": uninstall.said(p.action, words), "manual": uninstall.said(p.manual, words),
                       "paths": [] if p.kept else [str(x) for x in p.paths[:shown]],
                       "more": 0 if p.kept else max(0, len(p.paths) - shown)} for p in parts],
            "servers": len(servers), "server_ids": servers, "worlds": worlds,
            "running": self._running_servers(),
            "lockbox_warning": any(p.key == "lockbox" and p.present and not p.kept for p in parts),
        }

    def uninstall_start(self, q, b) -> dict:
        """Uninstall: the tick boxes and the password typed again. Runs in the background (follow it
        with GET /api/hub/uninstall/progress?id=...); Craft Conductor closes once the page has the report."""
        if self.hub.is_single:
            raise ApiError(400, "this Craft Conductor was started with `craft-conductor run`: remove it with "
                                "`craft-conductor uninstall` where it runs")
        if set(b) - {"password", "stop_players", *self.UNINSTALL_TICKS}:
            raise ApiError(400, "only the tick boxes and the password can be sent")
        words = self._uninstall_words(q)
        choices = self._uninstall_choices(b, query=False)
        if not isinstance(b.get("stop_players", False), bool):
            raise ApiError(400, "stop_players is a tick box: true or false")
        auth = self.web.auth
        self.web._attempt(["uninstall"], time.time())
        if not isinstance(b.get("password"), str) or not auth.check(b["password"]):
            raise ApiError(403, "wrong PIN" if auth.mode == "pin" else "wrong password")
        with self._uninstall_lock:  # (one at a time)
            if self.uninstall_job is not None:
                raise ApiError(409, "Craft Conductor is already being removed")
            if (m := self.hub.moving()) and m.get("running"):
                raise ApiError(409, "Craft Conductor is moving its files to another folder: uninstall when it's done")
            running = self._running_servers() if b.get("stop_players") is not True else []
            on = [f"{s['name']} ({s['players']})" for s in running if s["players"]]
            left = [s["name"] for s in running if s["players"] is None]
            if on:
                raise ApiError(409, "Players are on " + ", ".join(on) +
                               ". They're told in game and given a minute before the server stops.", confirm="players")
            if left:
                raise ApiError(409, "Players may still be on " + ", ".join(left) +
                               ": its Minecraft is still running from before, so they can't be told first.", confirm="players")
            runner = self._uninstall_runner()
            parts = self._uninstall_parts(choices, runner)
            job = self.uninstall_job = UninstallJob(choices.servers or choices.backups, words)
            self.hub.uninstalling = True  # (from now on the rest of the control panel answers nothing)
        log.info("removing Craft Conductor from this computer (asked from the control panel)")
        threading.Thread(target=self._uninstall_run, args=(job, parts, runner), daemon=True, name="uninstall").start()
        return {"ok": True, "id": job.id}

    def _uninstall_run(self, job: UninstallJob, parts: list, runner) -> None:
        from . import desktop
        set_current_server(None)
        state_dir = self.hub.state_dir

        def progress(key: str, label: str, status: str) -> None:
            if key == "state" and status == "working":
                desktop.let_go_of_logs(state_dir)  # (R7: Windows can't delete a log file held open)
            job.progress(key, label, status)
        try:
            report = uninstall.run(parts, runner=runner, progress=progress, stop_servers=self._stop_servers_for_uninstall)
            if line := uninstall.remove_empty_home(self.hub.home.resolve()):
                report.removed.append(line)
            text, report = report.as_text(job.words), report.said(job.words)
            saved = error = None
            if report.manual:
                try:
                    saved = str(uninstall.save_report(text))
                except OSError as e:
                    error = uninstall.phrase("This report couldn't be saved ({why}): copy it from here.",
                                             why=uninstall.why(e)).said(job.words)
            job.finish({"removed": report.removed, "kept": report.kept, "failed": report.failed, "manual": report.manual,
                        "text": text, "saved": saved, "save_error": error})
        except Exception as e:  # (run() carries on past each part: this is the unexpected)
            log.exception("the uninstall stopped")
            job.fail(uninstall.phrase("The uninstall stopped: {why}. Run `craft-conductor uninstall` to finish it.",
                                      why=str(e)).said(job.words))
        self._close_soon(self.UNINSTALL_EXIT_AFTER)  # (when the page doesn't come for the report)

    def _close_soon(self, seconds: float) -> None:
        timer = threading.Timer(seconds, self.hub.stop_requested.set)
        timer.daemon = True  # (never what keeps the program running: the Windows program file waits for it to end)
        timer.start()

    def _stop_servers_for_uninstall(self) -> list[Path]:
        """Stop every server the usual way (its manager asked to stop: players on it are told in game and
        given a minute), and the throwaway servers (a map's, a mod test's); then, as the command does,
        the servers another Craft Conductor window or `craft-conductor run` looks after (and, with
        servers or backups ticked, any answering on its port). Returns the folders, as the inventory
        has them, of the servers still running; a server still running that the inventory doesn't
        know raises, so every server is kept (never a guess that lets one be deleted)."""
        from . import daemon as daemonmod
        self.hub.stop_throwaway_servers()
        roots = uninstall.servers_of(self.hub.home)
        started, asked, mine = time.monotonic(), {}, []
        for sid, d in list(self.hub.daemons.items()):
            thread = self.hub._threads.get(sid)
            if thread is None or not thread.is_alive():
                continue
            daemonmod.request_stop_in(d.m.config.state_dir, uninstall.PLAYERS_TOLD)
            mine.append(sid)
            asked[sid] = (d, thread, started + daemonmod.STOP_WARNING + d.m.config.server.stop_timeout + self.UNINSTALL_STOP_GRACE)
        still: list[str] = []
        while asked:
            time.sleep(0.2)
            for sid, (d, thread, deadline) in list(asked.items()):
                if not thread.is_alive():
                    if d.left_running():  # (left running from before, it was told to stop and didn't, #609)
                        still.append(sid)
                    del asked[sid]
                elif time.monotonic() > deadline:
                    still.append(sid)
                    del asked[sid]
        unknown = [sid for sid in still if sid not in roots]
        if unknown:
            raise RuntimeError(uninstall.phrase("{servers} may still be running, and isn't among the servers found",
                                                servers=", ".join(unknown)))
        job = self.uninstall_job
        held = [roots[sid] for sid in still]
        elsewhere = uninstall.stop_others(list(roots.values()), check_ports=job.check_ports if job else True,
                                          unanswered=self.UNINSTALL_STOP_UNANSWERED, own_pid=os.getpid(),
                                          told=[roots[sid] for sid in mine if sid in roots])
        return held + [root for root in elsewhere if root not in held]

    def uninstall_progress(self, q, b) -> dict:
        """Where the uninstall is: the steps so far, then the report. Once the page has the report,
        Craft Conductor closes (the page keeps showing it)."""
        job = self.uninstall_job
        if job is None or q.get("id") != job.id:
            raise ApiError(404, "no uninstall is under way")
        answer = job.to_dict()
        if answer["state"] != "running":
            self._close_soon(0.5)  # (after this answer is sent)
        return answer

    def saves(self, q, b) -> dict:
        """Singleplayer worlds on this computer, to start a server from (or put on one)."""
        from . import world
        return {"worlds": world.list_saves()}

    def discord_status(self, q, b) -> dict:
        """Keep a live status message in a channel ("" stops it)."""
        try:
            self.hub.set_discord_status(str(b.get("channel", "")).strip())
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        return {"ok": True, **self.hub.discord_settings()}

    def open_folder(self, q, b) -> dict:
        from . import opener
        where = {"home": self.hub.home, "exports": self.hub.exports_dir, "servers": self.hub.servers_dir,
                 "backups": self.hub.backups_location}.get(str(b.get("what", "")))
        if where is None:
            raise ApiError(400, "unknown folder")
        where.mkdir(parents=True, exist_ok=True)
        if not opener.open_path(where):
            raise ApiError(500, f"couldn't open a file manager; the folder is {where}")
        return {"ok": True, "path": str(where)}

    # ------------------------------------------- a server on another computer (SSH)
    def remote_install(self, q, b) -> dict:
        """The SSH command that installs craft-conductor on a Linux computer, and where its panel will be."""
        from . import remoteinstall
        try:
            host, user, port = remoteinstall.check(b.get("host", ""), b.get("user", ""), b.get("port", 22))
        except remoteinstall.RemoteInstallError as e:
            raise ApiError(400, str(e)) from None
        rented = b.get("rented")
        rented = (not remoteinstall.on_home_network(host)) if rented is None else bool(rented)
        return {"command": remoteinstall.command_line(host, user, port, rented), "panel": remoteinstall.panel_url(host, rented),
                "rented": rented, "tunnel_command": remoteinstall.tunnel_command(host, user, port) if rented else None}

    def remote_install_open(self, q, b) -> dict:
        """Open a terminal on this computer running that command (OpenSSH asks for the password there)."""
        from . import remoteinstall
        info = self.remote_install(q, b)
        host, user, port = remoteinstall.check(b.get("host", ""), b.get("user", ""), b.get("port", 22))
        tunnel = b.get("tunnel") is True and info["rented"]
        try:
            remoteinstall.launch(host, user, port, rented=info["rented"], tunnel=tunnel)
        except (remoteinstall.RemoteInstallError, OSError) as e:
            raise ApiError(400, str(e)) from None
        log.info("opened an SSH window %s %s@%s", "to the control panel of" if tunnel else "to install Craft Conductor on", user, host)
        return {**info, "ok": True}

    def stage(self, q, handler) -> dict:
        if handler.headers.get("X-CRAFT-CONDUCTOR") != "1":
            raise ApiError(403, "missing X-CRAFT-CONDUCTOR header")
        name = own_file_name(q.get("filename", ""), "only .jar and .zip files can be added here", ".jar", ".zip")
        if name.startswith(pinghelper.PREFIX):   # (as upload_local: the new server would take it for the helper)
            raise ApiError(400, "that file name is kept for Craft Conductor's own ping helper: rename the file")
        staged = self.hub.stage_upload(handler, name, MAX_ARCHIVE if name.endswith(".zip") else MAX_UPLOAD)
        if name.endswith(".zip"):  # a world: what's known of it, for the setup page's World card (#234)
            from . import world
            try:
                info = world.inspect_zip(self.hub.staging_dir / staged["id"] / name)
                staged["world"] = {"version": info.get("version"), "mods": info.get("mods") or []}
            except (world.WorldError, OSError):
                pass  # (not a world, or damaged: said when it's used)
        return staged

    def manual_needed(self, q, b) -> dict:
        """Of a new server's chosen modpack and mods, the CurseForge files whose authors don't let
        other apps download them: the setup page links each one before the server is created."""
        from . import handdownload
        mods = b.get("mods") or []
        if not isinstance(mods, list) or len(mods) > handdownload.MAX_MODS:
            raise ApiError(400, "too many mods")
        picked = [(str(m.get("id")), m.get("channel") if isinstance(m.get("channel"), str) else None)
                  for m in mods if isinstance(m, dict) and re.fullmatch(r"\d{1,10}", str(m.get("id")))]
        pack = str(b.get("modpack_version") or "")
        if pack and not re.fullmatch(r"curseforge:\d{1,10}", pack):
            pack = ""  # (Modrinth packs have nothing to download by hand)
        exclude = [str(x) for x in (b.get("modpack_exclude") or [])][:5000] if isinstance(b.get("modpack_exclude"), list) else []
        minecraft = str(b.get("minecraft") or "")
        if minecraft and not re.fullmatch(r"\d+(\.\d+){1,3}(-[A-Za-z0-9.]+)?|\d{2}w\d{2}[a-z]", minecraft):
            raise ApiError(400, "that isn't a Minecraft version")
        if not picked and not pack:
            return {"mods": []}
        try:
            return {"mods": handdownload.needed(self.hub.http, self.curseforge_key_now(), str(b.get("loader") or ""),
                                                minecraft, picked, pack, exclude)}
        except (ModError, HttpError) as e:
            raise ApiError(400 if isinstance(e, ModError) else 502, str(e)) from None

    def manual_stage(self, q, handler) -> dict:
        """A mod downloaded by hand for a server that isn't made yet: kept (under the name the
        server will look for) only when CurseForge's checksum says it's a file the page asked for."""
        from . import handdownload
        if handler.headers.get("X-CRAFT-CONDUCTOR") != "1":
            raise ApiError(403, "missing X-CRAFT-CONDUCTOR header")
        name = safearchive.printable(str(q.get("filename", "")), 100)  # (what it's called on the person's computer)
        staged = self.hub.stage_upload(handler, "upload.jar", MAX_UPLOAD)
        folder = self.hub.staging_dir / staged["id"]
        found = handdownload.match(folder / "upload.jar")
        if found is None or not safe_file_name(found["filename"]):
            rmtree(folder, ignore_errors=True)
            raise ApiError(400, f"{name} isn't one of the mods to download by hand (or it's another version of it): "
                                "download it again from its link")
        (folder / "upload.jar").rename(folder / found["filename"])
        log.info("received %s, downloaded by hand for a new server", found["filename"])
        return {"id": staged["id"], "filename": found["filename"], "name": found["name"]}

    def manual_look(self, q, b) -> dict:
        """The setup page's mods to download by hand that it still misses (``filenames``), found where
        the browser saved them, or in ``folder`` (chosen on the page just this time): each one copied
        to the staging area, as if it had been dropped on the page."""
        import secrets
        from . import handdownload
        names = b.get("filenames")
        if not isinstance(names, list) or len(names) > handdownload.MAX_MODS:
            raise ApiError(400, "too many mods")
        files = handdownload.wanted_named([str(x) for x in names])  # (only files the page was told about)
        ids: dict[str, str] = {}

        def into(x: dict) -> Path:
            ids[x["filename"]] = secrets.token_hex(8)
            return self.hub.staging_dir / ids[x["filename"]] / x["filename"]
        out = self.hub.look_for_hand_downloads(files, chosen_folder(b.get("folder")), into)
        for x in out["found"]:
            x["id"] = ids[x["filename"]]
        # (names Craft Conductor wasn't told about: it was restarted since the page asked. The page asks again, #243)
        known = {x["filename"] for x in files}
        out["unknown"] = [n for n in dict.fromkeys(str(x) for x in names) if n not in known]
        return out

    def hand_folders_info(self, q=None, b=None) -> dict:
        """Where mods downloaded by hand are looked for: this computer's Downloads folder (None when
        Craft Conductor can't see one), and the folders the owner said to always look in."""
        from . import folders
        downloads = folders.downloads_dir()
        return {"downloads": str(downloads) if downloads else None, "folders": self.hub.hand_folders()}

    def save_hand_folders(self, q, b) -> dict:
        """Always look in a folder (``add``), or not any more (``remove``)."""
        if b.get("add"):
            self.hub.remember_hand_folder(chosen_folder(b["add"]))
        elif isinstance(b.get("remove"), str):
            self.hub.forget_hand_folder(b["remove"])
        else:
            raise ApiError(400, "say which folder to add or remove")
        return self.hand_folders_info()

    def import_server(self, q, b) -> dict:
        """Import a server: an export uploaded to the staging area (``id``), or one in the exports
        folder (``export``, as GET /api/hub/exports lists it: nothing to upload)."""
        password = str(b["password"]) if b.get("password") else None
        if b.get("export"):
            return {"ok": True, **self.hub.import_export(str(b["export"]), password=password, skip_locked=bool(b.get("skip_locked")))}
        return {"ok": True, **self.hub.import_server(str(b.get("id", "")), password=password, skip_locked=bool(b.get("skip_locked")))}

    def locations_info(self, q=None, b=None) -> dict:
        """Where servers, backups and exports are kept; whether the owner has chosen (the page asks
        once), why they can't be changed here (``why_not``), and the move under way (``move``)."""
        from . import locations as locmod
        hub = self.hub
        if hub.is_single:
            cfg = hub._single.m.config
            return {"servers": str(cfg.root), "backups": str(cfg.backups.dir), "exports": str(cfg.root / "exports"),
                    "chosen": True, "single": True, "move": None, "defaults": None,
                    "why_not": "This Craft Conductor runs one server in its own folder (`craft-conductor run`): "
                               "its backups and exports stay there."}
        loc = hub.locations()
        return {"servers": str(loc["servers"]), "backups": str(loc["backups"]) if loc["backups"] else None,
                "exports": str(loc["exports"]), "chosen": loc["chosen"], "single": False, "why_not": locmod.choosable(),
                "defaults": locmod.stored(locmod.defaults(hub.home), False), "move": hub.moving()}

    def save_locations(self, q, b) -> dict:
        """Choose where servers, backups ("" for each server's own folder) and exports are kept.
        Without ``go``: what it would do (to ask first). With it: saved, and what's there moved."""
        wanted = {k: "" if b[k] is None else str(b[k]) for k in ("servers", "backups", "exports") if k in b}
        return {**self.hub.change_locations(wanted, go=bool(b.get("go"))), "locations": self.locations_info()}

    def new_folder(self, q, b) -> dict:
        """The folder browser's New folder…: made in ``parent``, then listed."""
        from . import folders
        try:
            return folders.listing(str(folders.make(str(b.get("parent") or ""), str(b.get("name") or ""))))
        except folders.FolderError as e:
            raise ApiError(400, str(e)) from None

    def folder_list(self, q, b) -> dict:
        """The folder browser: the folders in a folder on this computer (never the files in it), or,
        without a ``path``, where to start (the home folder, Documents, Downloads, the drives)."""
        from . import folders
        from .folderpicker import available
        path = folders.nearest(q.get("path", "")) if q.get("nearest") == "1" else q.get("path")  # (opening: #145)
        picker = available()  # (Browse…: the page offers it in a browser on this computer only, #229)
        if not path:
            return {"path": None, "parent": None, "folders": folders.places(), "more": False, "picker": picker}
        try:
            return {**folders.listing(path), "picker": picker}
        except folders.FolderError as e:
            raise ApiError(400, str(e)) from None

    def pick_folder(self, q, b) -> dict:
        """Browse…: this computer's own folder picker, opened on its screen (LOCAL_ONLY, the owner's).
        The page checks the folder chosen as it checks a typed one (folder_list). Waits for the picker:
        each request has its own thread, so the rest of the page carries on meanwhile."""
        from . import folderpicker
        start = b.get("start") if isinstance(b.get("start"), str) else ""
        title = b.get("title") if isinstance(b.get("title"), str) else "Choose a folder"
        try:
            return {"path": folderpicker.pick(start[:1000], title)}
        except folderpicker.PickerError as e:
            raise ApiError(409, str(e)) from None

    def port_check(self, q, b) -> dict:
        try:
            port = int(q.get("port", ""))
        except ValueError:
            raise ApiError(400, "the port must be a number") from None
        if not 1024 <= port <= 65535:
            raise ApiError(400, "pick a port between 1024 and 65535")
        return self.hub.port_info(port, exclude=q.get("exclude") or None)

    def save_share(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "friend downloads need `craft-conductor start` (the server list)")
        try:
            port = int(b.get("port", 8766))
        except (TypeError, ValueError):
            raise ApiError(400, "the port must be a number") from None
        if not 1024 <= port <= 65535 or port in (self.web.port, self._port()):
            raise ApiError(400, "pick a port between 1024 and 65535 that the control panel isn't using")
        if (server := self.hub.ports().get(port)) is not None:
            raise ApiError(400, f"port {port} is a Minecraft server's port here ({server}); pick another")
        address = str(b.get("address", "")).strip()
        if address and not re.fullmatch(r"[A-Za-z0-9.-]{1,253}|\[[0-9A-Fa-f:]{2,45}\]|[0-9A-Fa-f:]{2,45}", address):
            raise ApiError(400, "the address should be a host name or IP address, without http:// or a port")
        self.hub.save_share(port, address)
        log.info("friend download settings: port %s, address %s", port, address or "(automatic)")
        return {"ok": True, "share": self.hub.share_status()}

    def _get_mojang(self) -> Mojang:
        if self._mojang is None:
            self._mojang = Mojang(self.hub.http)
        return self._mojang

    def new_server_options(self, q, b) -> dict:
        return {**setup_options(self._get_mojang()), "pending": True, "network_option": False,
                "port": self.hub.free_port(), "open_port": self.hub.pick_open_port(),
                "server_dir": str(self.hub.servers_dir / "<name>"), "current": None}

    def create(self, q, b) -> dict:
        from . import filecheck
        spec = setupmod.SetupSpec.from_dict(b)
        spec.port_used_by = functools.partial(port_used_by, self.hub, spec)
        checked = self.hub.setup_checks.get(filecheck.setup_fingerprint(spec))
        if checked and checked.get("problems"):  # (the setup page waits for this too)
            raise ApiError(409, "these mods wouldn't start together: " + checked["problems"][0]["text"] +
                           "\nFix it in Manage Mods first.")
        return {"ok": True, "id": self.hub.create(spec)}

    def network(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "set [web] host in craft-conductor.toml for `craft-conductor run`")
        enabled = b.get("enabled") is True
        with self.web.network_lock:
            if enabled and not self.web.remote_ok():
                raise ApiError(400, "first set a strong password (" + webauth.STRONG_RULES + "); "
                                    "PINs can't be used for access from other devices")
            self.hub.save_web(host="0.0.0.0" if enabled else "127.0.0.1")
            if not enabled:
                self.web.devices.cancel_codes()
        log.info("network access to the control panel saved: %s (waiting for the listener to apply it)", "on" if enabled else "off")
        return {"ok": True, "restart_needed": enabled != (self.web.host in ("0.0.0.0", "::"))}

    def apply_network(self, q, b) -> dict:
        if self.hub.is_single:
            raise ApiError(400, "remote access changes need Craft Conductor's server list")
        self.web.apply_network()
        return {"ok": True}

    def accept_notice(self, q, b) -> dict:
        if b.get("version") != notice.NOTICE_VERSION:
            raise ApiError(409, "the notice has changed; reload the page")
        notice.accept(self.hub.root, by="web")
        log.info("first-run notice accepted in the web UI")
        return {"ok": True}

    def self_update_status(self, q, b) -> dict:
        """Where the update stands, and (with ?expected=<version>) whether this running copy is that
        version: how the page that asked for an update knows the new one has started."""
        return {"version": __version__, "matches": selfupdate.same_version(q.get("expected", ""), __version__),
                "self_update": self.hub.self_update_info(), "update_result": self.hub.update_result()}

    def check_self_update(self, q, b) -> dict:
        """Look for a newer Craft Conductor now (the check button). Whatever is found is returned, Later
        or not: this is the person asking, not the automatic offer."""
        message = self.hub.check_self_update()
        return {"ok": True, "message": message, "self_update": self.hub.self_update_info()}

    def apply_self_update(self, q, b) -> dict:
        """Update Now: accepted once. Pressing it again (or from another browser) while it's under way
        starts nothing and says so."""
        try:
            started = self.hub.start_self_update(str(b.get("version") or ""))
        except LookupError as e:
            raise ApiError(404, str(e)) from None
        except ValueError as e:
            raise ApiError(409, str(e)) from None
        except selfupdate.SelfUpdateError as e:
            raise ApiError(400, str(e)) from None
        return {"ok": True, "started": started, "self_update": self.hub.self_update_info()}

    def defer_self_update(self, q, b) -> dict:
        """Later: no automatic offer of this update until Craft Conductor is restarted. The update stays
        available (the red dots, the check button)."""
        self.hub.updater.defer(str(b.get("version") or "") or None)
        return {"ok": True, "self_update": self.hub.self_update_info()}

    def set_update_channel(self, q, b) -> dict:
        """Stable releases only (the default), or betas too; then look on that channel."""
        channel = b.get("channel")
        if channel not in selfupdate.CHANNELS:
            raise ApiError(400, "pick stable or beta")
        self.hub.set_update_channel(channel)
        return {"ok": True, "channel": channel, "message": self.hub.check_self_update(),
                "self_update": self.hub.self_update_info()}


# What writes the server's files, or copies them (nothing can pause that Minecraft's saving), and what has to tell it
# something: not while one left running by an earlier Craft Conductor has them (leftover.py, #609).
NOT_WHILE_LEFT_RUNNING = (
    "/api/server/start", "/api/server/restart", "/api/updates/apply", "/api/updates/remove-and-upgrade", "/api/updates/rehearsal",
    "/api/beta/test", "/api/modpack/update", "/api/setup", "/api/mods/jar", "/api/mods/jar/to-players", "/api/mods/local",
    "/api/client/local/to-server", "/api/backups/create", "/api/backups/restore", "/api/backups/area", "/api/world/replace",
    "/api/export", "/api/configs/file", "/api/settings", "/api/server-icon", "/api/server-icon/remove", "/api/players/action",
    "/api/reach", "/api/webmap/add", "/api/webmap/accept", "/api/webmap/port",
    "/api/command", "/api/broadcast", "/api/world/rule", "/api/world/border", "/api/world/chunky", "/api/performance/lag",
    "/api/performance/spark")

# What only writes the server's files: not while an update can still put them back as they were (#747). Settings and a
# request to join look for themselves: a part of them is kept elsewhere.
NOT_WHILE_UPDATING = (
    "/api/mods/jar", "/api/mods/jar/to-players", "/api/mods/local", "/api/client/local/to-server", "/api/configs/file",
    "/api/server-icon", "/api/server-icon/remove", "/api/players/action", "/api/webmap/accept", "/api/webmap/port")


class Api:
    """One server's part of the API: /api/servers/<id>/... (or /api/... with a single server)."""

    def __init__(self, web: WebUI, daemon: Daemon, sid: str):
        from .webmap import Availability
        self.web = web
        self.d = daemon
        self.sid = sid
        self._webmaps = Availability()  # which web maps Modrinth has a build of (asked rarely)
        r: dict[tuple[str, str], Callable[[dict, dict], Any]] = {}
        get = lambda p, f: r.__setitem__(("GET", p), f)    # noqa: E731
        post = lambda p, f: r.__setitem__(("POST", p), f)  # noqa: E731
        get("/api/status", self.status)
        get("/api/console", self.console)
        get("/api/events", self.events)
        post("/api/command", self.command)
        # (Start outside the server's hours: the page asks how long to keep it on, "keep": 1h | 2h | stop)
        post("/api/server/start", lambda q, b: self._job("start", self.d.start_kept_on,
                                                         str((b or {}).get("keep") or "")[:8] or None))
        post("/api/server/stop", lambda q, b: {"ok": True, "job": "stop"} if self.d.call_off_restart()  # (#205)
             else self._job("stop", self.d.stop_server))
        post("/api/server/restart", lambda q, b: self._job("restart", self.d.restart_server, bool((b or {}).get("warn"))))
        get("/api/updates", lambda q, b: {"check": self.d.last_check})
        get("/api/updates/readiness", self.readiness)
        get("/api/beta", self.betas)
        post("/api/updates/check", lambda q, b: self._job("update check", self.d.check_only, b.get("target")))
        post("/api/updates/apply", lambda q, b: self._job(
            "update", self.d.check_for_updates, True, b.get("target") or None))
        get("/api/modpack", self.modpack)
        post("/api/modpack/check", self.modpack_check)
        post("/api/modpack/update", self.modpack_update)
        get("/api/setup", self.setup_options)
        post("/api/setup", self.setup_apply)
        get("/api/mods", self.mods)
        get("/api/mods/search", self.search)
        post("/api/mods/add", self.add_mod)
        post("/api/mods/remove", self.remove_mod)
        post("/api/mods/jar", self.set_jar)
        post("/api/mods/required", self.set_required)
        get("/api/mods/versions", self.mod_versions)
        post("/api/mods/pin", self.pin_mod)
        post("/api/mods/players", self.players_mod)
        post("/api/mods/side", self.mod_side)
        post("/api/mods/filecheck", self.start_filecheck)
        post("/api/manual/upload", lambda q, b: None)  # handled specially (raw body)
        post("/api/manual/stop", self.stop_manual_wait)
        post("/api/manual/look", self.manual_look)
        get("/api/players/skin", lambda q, b: None)    # handled specially (an image)
        get("/api/backups", self.backups)
        post("/api/backups/create", self.create_backup)
        post("/api/backups/restore", self.restore_backup)
        get("/api/backups/changes", self.backup_changes)
        post("/api/backups/check", self.check_backup)
        post("/api/backups/area", self.restore_area)
        get("/api/backups/cloud", self.cloud_backups)
        post("/api/backups/cloud/copy", self.cloud_copy)
        post("/api/backups/cloud/fetch", self.cloud_fetch)
        post("/api/open", self.open_folder)
        get("/api/play-here", self.play_here_info)
        get("/api/doctor", self.doctor)
        get("/api/performance", self.performance)
        get("/api/join-requests", self.join_requests)
        get("/api/bedrock", self.bedrock)
        get("/api/bedrock/check", self.bedrock_check)
        get("/api/tunnel", self.tunnel)
        get("/api/reach", self.reach)
        post("/api/reach", self.set_reach)
        get("/api/world/tools", self.world_tools)
        get("/api/modsets", self.modsets)
        post("/api/modsets/save", self.modset_save)
        post("/api/modsets/restore", self.modset_restore)
        post("/api/modsets/delete", self.modset_delete)
        post("/api/modsets/import", self.modset_import)
        get("/api/modsets/export", lambda q, b: None)  # sent by the request handler (a .json file)
        get("/api/modpack/make", self.make_modpack)
        get("/api/modpack/make/download", lambda q, b: None)  # sent by the request handler (the pack's file)
        post("/api/world/rule", self.world_rule)
        post("/api/world/border", self.world_border)
        post("/api/world/chunky", self.world_chunky)
        get("/api/webmap", self.webmap)
        post("/api/webmap/add", self.webmap_add)
        post("/api/webmap/accept", self.webmap_accept)
        post("/api/webmap/port", self.webmap_port)
        post("/api/join-requests/answer", self.answer_join_request)
        post("/api/performance/spark", self.spark_profile)
        get("/api/performance/lag", self.lag_status)
        post("/api/performance/lag", self.start_lag_finder)
        post("/api/performance/lag/stop", self.stop_lag_finder)
        post("/api/doctor/internet", self.doctor_internet)
        post("/api/doctor/fix", self.doctor_fix)
        post("/api/problem/fix", self.problem_fix)
        get("/api/doctor/report", lambda q, b: None)  # sent by the request handler (a zip)
        post("/api/play-here", self.play_here)
        post("/api/world/replace", self.replace_world)
        post("/api/updates/remove-and-upgrade", self.remove_and_upgrade)
        get("/api/updates/rehearsal", self.rehearsal_status)
        post("/api/updates/rehearsal", self.start_rehearsal)
        post("/api/updates/rehearsal/stop", self.stop_rehearsal)
        post("/api/mods/check", lambda q, b: self._check(b, client=False))
        post("/api/client/check", lambda q, b: self._check(b, client=True))
        post("/api/beta/test", self.test_beta)
        get("/api/configs", lambda q, b: configs.grouped(self.m.server_dir, self.m.lock.mods))
        get("/api/configs/file", lambda q, b: configs.read(self.m.server_dir, q.get("path", "")))
        post("/api/configs/file", self.save_config)
        get("/api/export", self.exports)
        post("/api/export", self.export)
        post("/api/export/delete", self.delete_export)
        get("/api/export/download", self.exports)  # streamed by the request handler
        get("/api/players", self.players)
        get("/api/players/online", self.players_online)
        post("/api/broadcast", self.broadcast)
        get("/api/players/activity", self.player_activity)
        post("/api/players/action", self.player_action)
        get("/api/java", self.java)
        post("/api/java/install", self.java_install)
        post("/api/java/use", self.java_use)
        post("/api/java/scan", self.java_scan)
        post("/api/java/update", self.java_update)
        post("/api/java/remove", self.java_remove)
        get("/api/settings", self.settings)
        post("/api/settings", self.save_settings)
        get("/api/server-icon", lambda q, b: None)    # handled specially (an image)
        post("/api/server-icon", self.set_server_icon)
        post("/api/server-icon/remove", self.remove_server_icon)
        get("/api/browse/search", lambda q, b: browse_search(self._browser(), q, self.m))
        get("/api/browse/project", lambda q, b: browse_project(self._browser(), q))
        get("/api/browse/categories", lambda q, b: browse_categories(self._browser(), q))
        get("/api/browse/added", self.browse_added)
        post("/api/mods/add-many", self.add_many)
        get("/api/mods/requires", lambda q, b: requirements_query(self._modrinth(), q, self.m, self.m.providers.get("curseforge")))
        post("/api/mods/local", self.upload_local)
        get("/api/client", self.client)
        post("/api/client", self.save_client)
        post("/api/client/new-link", self.new_client_link)
        post("/api/client/stop-link", self.stop_client_link)
        post("/api/client/discord", self.post_to_discord)
        post("/api/client/local", self.upload_client_jar)
        post("/api/client/local/remove", self.remove_client_jar)
        post("/api/client/local/to-server", self.client_jar_to_server)
        post("/api/mods/jar/to-players", self.server_jar_to_players)
        get("/api/client/search", self.client_search)
        for path in NOT_WHILE_LEFT_RUNNING:
            r["POST", path] = self._first(self._check_left_running, r["POST", path])
        for path in NOT_WHILE_UPDATING:
            r["POST", path] = self._first(self._check_updating, r["POST", path])
        self.routes = r
        self.sampler = stats.Sampler()
        self._skins: Skins | None = None

    def set_server_icon(self, q, b) -> dict:
        """The picture players see in Minecraft's server list: a 64 × 64 PNG the page made, as base64."""
        data = b.get("png")
        if not isinstance(data, str) or not data:
            raise ApiError(400, "choose a picture first")
        if len(data) > servericon.MAX_BYTES * 4 // 3 + 4:  # (refused before it's decoded)
            raise ApiError(400, f"that picture is too big; a server icon is at most {servericon.MAX_BYTES // 1024} KB")
        try:
            png = base64.b64decode(data, validate=True)
        except ValueError:
            raise ApiError(400, "that picture couldn't be read") from None
        try:
            servericon.save(self.m.server_dir, png)
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        log.info("new server icon (Minecraft shows it from the next restart)")
        return {"ok": True, "icon": servericon.stamp(self.m.server_dir)}

    def remove_server_icon(self, q, b) -> dict:
        if servericon.remove(self.m.server_dir):
            log.info("server icon removed: back to Minecraft's own")
        return {"ok": True}

    @property
    def skins(self) -> Skins:
        if self._skins is None or self._skins.server_dir != self.m.server_dir:  # the config may change
            self._skins = Skins(self.m.config.state_dir / "skins", self.m.server_dir)
        return self._skins

    @property
    def m(self):
        return self.d.m

    def _check_left_running(self) -> None:
        if self.d.left_running():
            raise ApiError(409, LeftRunning.WORDS)

    def _check_updating(self) -> None:
        if self.m.may_go_back():
            self._check_left_running()  # (its Minecraft, left running since that update: first)
            raise ApiError(409, "The server is being updated. Try again when that's done." if self.d.job else
                           "The last update still has to be undone. Start the server first, then try again.")

    @staticmethod
    def _first(check, fn):
        def ask(q, b):
            check()
            return fn(q, b)
        return ask

    def _job(self, name: str, fn, *args) -> dict:
        if not self.d.submit(name, fn, *args):
            raise ApiError(409, f"busy: {self.d.job['name'] if self.d.job else 'another task'} is running")
        return {"ok": True, "job": name}

    # -------------------------------------------------------------- status
    def status(self, q, b) -> dict:
        d, m, lk = self.d, self.m, self.m.lock
        props = read_properties(m.server_dir / "server.properties")
        return {
            "version": __version__,
            "state": d.state,
            "job": d.job,
            "hours": d.hours_info(),  # (the Schedule's hours: whether Start asks how long to keep it on)
            "last_job": d.last_job,
            "want_running": d.want_running,
            "gave_up": d.gave_up,  # (it's off because it wouldn't run: Stop keeps it off)
            "uptime": time.time() - d.started_at if d.started_at and d.state == "running" else None,
            "minecraft": lk.minecraft,
            "loader": lk.loader or m.config.server.loader,
            "loader_version": lk.loader_version,
            "java_major": lk.java_major,
            "java_forced": m.config.java_version,
            "mods": len(lk.mods),
            "players": sorted(d.players),
            "max_players": number(props, "max-players", 20),
            "motd": server_name(props),
            "port": props.get("server-port", "25565"),
            "server_dir": str(m.server_dir),
            "strategy": m.config.updates.strategy,
            "auto_upgrade": m.config.updates.auto_upgrade,
            "update": self._update_summary(),
            "notice_accepted": notice.accepted(self.web.hub.root),
            "setup_pending": d.setup_pending,
            "self_update": self.web.hub.self_update_info(),
            "update_channel": self.web.hub.update_channel(),
            "id": self.sid,
            "auth": self.web.auth.info(),
            "resources": self._resources(),
            "disk": self._disk_usage(),
            "problem": d.shown_problem,
            # Setup paused for mods downloaded by hand: the page's manual downloads panel.
            "manual_wait": (d.last_check or {}).get("manual") or [] if d.waiting_for_manual else None,
        }

    def _disk_usage(self) -> dict | None:
        """Filesystem capacity, without recursively scanning world or backup files."""
        try:
            volume = shutil.disk_usage(self.m.server_dir if self.m.server_dir.exists() else self.m.config.root)
            return {"total_bytes": volume.total, "used_bytes": volume.used, "free_bytes": volume.free}
        except OSError:
            return None

    def _resources(self) -> dict | None:
        """CPU and memory use of the running server, for the dashboard's bars."""
        proc = self.d.proc
        pid = proc.proc.pid if proc and proc.running and getattr(proc, "proc", None) else None
        usage = self.sampler.read(pid)
        if usage is None:
            return None
        total = setupmod.total_ram_gb()
        return {**usage,
                "memory_max_bytes": stats.heap_bytes(self.m.config.server.memory, setupmod.suggested_memory_gb(total)),
                "system_memory_bytes": int(total * 1024 ** 3) if total else None}

    def readiness(self, q, b) -> dict:
        """For one Minecraft version (default: the newest release): is the loader ready, and does
        each installed mod have a build for it? green: a release; yellow: only alpha/beta
        builds; red: nothing yet; unknown: couldn't tell (a file of your own, or a lookup failed)."""
        from .mods.base import CHANNEL_RANK
        from .mods.modrinth import ModrinthProvider
        version = q.get("version") or self.m.mojang.latest_release()
        if not re.fullmatch(r"\d+(\.\d+){1,3}(-[A-Za-z0-9.]+)?|\d{2}w\d{2}[a-z]", version):
            raise ApiError(400, "that isn't a Minecraft version")
        loader = self.m.loader
        try:
            loader_version = loader.latest_version(version)
            # (red: the loader has nothing for it yet; unknown: its list is incomplete just now)
            loader_state = "green" if loader_version else "unknown" if loader.missing_reason(version) else "red"
        except HttpError:
            loader_version, loader_state = None, "unknown"
        mods = list(self.m.lock.mods)
        loaders = loader.mod_loaders
        channels: dict[str, str | None] = {}
        modrinth_ids = [x.project_id for x in mods if x.source == "modrinth" and not x.manual and not x.datapack]
        from . import webmap
        # A web map that was added but isn't installed yet counts like any installed mod.
        pending_map = None if webmap.installed(mods) else webmap.installed(self.m.config.mods)
        if pending_map and loaders:
            modrinth_ids.append(webmap.MAPS[pending_map]["project"])
        provider = self.m.providers.get("modrinth")
        provider = provider if isinstance(provider, ModrinthProvider) else ModrinthProvider(self.m.http)
        if modrinth_ids and loaders:
            channels.update(provider.best_channels(modrinth_ids, loaders, version))
        datapacks = [x.project_id for x in mods if x.datapack]  # (their datapack builds, whatever the server type)
        pack_channels = provider.best_channels(datapacks, DATAPACK_LOADERS, version) if datapacks else {}
        names = {x.key: x.name for x in mods}
        out = []
        for x in mods:
            if x.datapack:
                channel = pack_channels.get(x.project_id, "unknown")
            elif x.source == "modrinth" and x.project_id in channels:
                channel = channels[x.project_id]
            else:  # CurseForge and others: ask the provider which versions each channel covers
                provider = self.m.providers.get(x.source)
                channel = "unknown"
                if provider is not None and loaders:
                    try:
                        spec = ModSpec(x.source, x.project_id)
                        channel = next((c for c in sorted(CHANNEL_RANK, key=CHANNEL_RANK.get)
                                        if version in provider.supported_versions(spec, loaders, c)), None)
                    except (HttpError, ModError):
                        channel = "unknown"
            state = {"release": "green", None: "red", "unknown": "unknown"}.get(channel, "yellow")
            out.append({"name": x.name, "key": x.key, "version": x.version_number, "state": state,
                        "channel": channel if channel not in (None, "unknown") else None,
                        "required": x.required, "needed_by": names.get(x.dependency_of or "", None)})
        order = {"red": 0, "yellow": 1, "unknown": 2, "green": 3}
        if pending_map:
            spec = webmap.MAPS[pending_map]
            channel = channels.get(spec["project"], "unknown") if loaders else "unknown"
            listed = next((m for m in self.m.config.mods if webmap.installed([m])), None)
            out.append({"name": spec["name"], "key": f"modrinth:{spec['project']}", "version": "", "installed": False,
                        "state": {"release": "green", None: "red", "unknown": "unknown"}.get(channel, "yellow"),
                        "channel": channel if channel not in (None, "unknown") else None,
                        "required": listed.required if listed else False, "needed_by": None})
        for name in self.m.unmanaged_jars():
            out.append({"name": name, "key": f"local:{name}", "version": "local file", "state": "unknown",
                        "channel": None, "required": True, "needed_by": None})
        out.sort(key=lambda m: (order[m["state"]], m["name"].lower()))
        return {"minecraft": version, "installed": self.m.lock.minecraft,
                "strategy": self.m.config.updates.strategy,
                "loader": {"name": loader.name, "state": loader_state, "version": loader_version},
                "mods": out, "counts": {k: sum(m["state"] == k for m in out) for k in order}}

    def _update_summary(self) -> dict | None:
        c = self.d.last_check
        if not c:
            return None
        return {"checked_at": c["checked_at"], "up_to_date": c["up_to_date"], "target": c["target"],
                "latest": c["latest"], "manual": len(c["manual"]), "lagging": c.get("lagging")}

    def console(self, q, b) -> dict:
        items, last = self.d.console.since(int(q.get("since", 0) or 0), 1000)
        return {"lines": [{"seq": i["seq"], "text": i["text"], "user": i.get("source") == "user"} for i in items],
                "last": last}

    def events(self, q, b) -> dict:
        items, last = self.d.events.since(int(q.get("since", 0) or 0), 200)
        return {"events": items, "last": last}

    def command(self, q, b) -> dict:
        command = str(b.get("command", "")).strip().lstrip("/")
        if not command:
            raise ApiError(400, "enter a command")
        if "\n" in command or "\r" in command:
            log.warning("refused a console command from the control panel: it had a line break")
            raise ApiError(400, "enter a single command (it can't have line breaks)")
        try:
            check_command(command)
        except ValueError as e:
            log.warning("refused a console command from the control panel: %s", e)
            raise ApiError(400, str(e)) from None
        self.d.send_command(command)
        return {"ok": True}

    # --------------------------------------------------------------- setup
    def setup_options(self, q, b) -> dict:
        from .packupdate import load_state
        return {**setup_options(self.m.mojang), "pending": self.d.setup_pending,
                "server_dir": str(self.m.server_dir),
                "network_option": self.web.hub.is_single,  # with several servers it's a craft-conductor setting
                "network_access": self.m.config.web.host in ("0.0.0.0", "::"),
                # (how friends outside join, as chosen when it was made: the progress page's "While you wait", #285)
                "reach": self.m.config.reach_way,
                # (what a modpack's own server settings replaced of what was chosen: said once setup is done, #632)
                "replaced": load_state(self.m.config.root)["settings"] if self.m.config.modpack and not self.d.setup_pending else [],
                "current": self._current_setup()}

    def _current_setup(self) -> dict | None:
        """What an existing craft-conductor.toml already asks for, so the setup page can start from it: a
        failed setup opened again shows what it was made with (#359): its mods (CurseForge ones and your own
        files too, which a retry can take out), its pack and its name, and all the rest of the form (#613)."""
        from .clientpack import local_jars
        cfg = self.m.config
        chosen = setupmod.as_chosen(cfg) if self.d.setup_pending else {}
        own = [s for s in cfg.mods if not s.pack and s.source in ("modrinth", "curseforge")]
        mods = [{"slug": s.id if s.source == "modrinth" else f"curseforge:{s.id}", "required": s.required,
                 "channel": s.channel, "datapack": s.datapack}
                for s in own if s.id != "fabric-api" or s.channel or len(own) == 1]  # (else setup adds it itself)
        local = self.m.unmanaged_jars() if self.d.setup_pending else []
        if local:  # (not the modpack's own: they come and go with it)
            packs = setupmod.packs_own(cfg.root, self.m.mods_dir)
            local = [x for x in local if x not in packs]
        client_local = [p.name for p in local_jars(cfg)] if self.d.setup_pending else []
        motd = setupmod.settings_as_chosen(cfg).get("motd", "")
        rec, note = cfg.modpack, setupmod.noted(cfg.root) if chosen else {}
        removed = []
        if rec is not None and self.d.setup_pending:  # (the pack's mods removed by hand stay removed, #395)
            from .packupdate import load_state
            removed = load_state(cfg.root)["removed"][:5000]
        named = motd.strip().lower() not in ("", "a minecraft server")  # (Minecraft's own default isn't a name given)
        if not (mods or local or client_local or rec or named or chosen) and cfg.server.minecraft == "latest" and cfg.server.loader == "fabric":
            return None  # the untouched default
        mem = re.fullmatch(r"(\d+)G", cfg.server.memory)
        pack = None if rec is None else {
            "source": rec.source, "project": rec.project, "name": rec.name, "removed": removed,
            "version_id": f"curseforge:{rec.version}" if rec.source == "curseforge" else rec.version}
        if note.get("modpack"):
            if pack is None:  # (the first try didn't get as far as putting it in)
                pack = {"source": "curseforge" if note["modpack"].startswith("curseforge:") else "modrinth", "project": "",
                        "name": note.get("modpack_name") or "", "removed": [], "version_id": note["modpack"]}
            if pack["version_id"] == note["modpack"] and note.get("modpack_exclude"):
                pack["removed_paths"] = note["modpack_exclude"]
        return {**chosen, "loader": cfg.server.loader, "minecraft": cfg.server.minecraft, "mods": mods,
                "memory_gb": int(mem.group(1)) if mem and 1 <= int(mem.group(1)) <= 64 else None,
                "local": local, "client_local": client_local, "motd": motd[:59] if named else "", "modpack": pack}

    def setup_apply(self, q, b) -> dict:
        if not self.d.setup_pending:
            raise ApiError(409, "this server is already set up")
        b = self._with_what_wasnt_taken(b)
        spec = setupmod.SetupSpec.from_dict(b)
        spec.port_used_by = functools.partial(port_used_by, self.web.hub, spec)
        self._setup_port(spec)
        from . import reach
        spec.reachable = spec.reach in ("playit", "forward") or bool(self.web.hub.why_reachable(self.d))
        if spec.reachable and spec.properties.get("white-list") == "false" and not spec.whitelist_off_ok:
            raise ApiError(409, reach.WHITELIST_OFF_WARNING, confirm="whitelist-off")  # (at every try, as for a new server: #633)
        root, server_dir = self.m.config.root, self.m.server_dir
        note = setupmod.noted(root)
        spec.owner_name = spec.owner_name or note.get("owner_name", "")
        chosen = (note.get("world") or {}).get("world", "")
        if chosen and not spec.world and getattr(self.d, "setup_without_world", False):
            # (the page said so once, at a try that failed before that could be noted, on a full disk)
            b = {**b, "replace_world": True}
        there = kept = None
        if chosen and spec.world in ("", chosen) and b.get("replace_world") is not True:
            # The world of the try before: in the server already, or still to be brought in (that try failed
            # before it was). Gone meanwhile: said now, a new world is never made instead (#613).
            spec.world, there, kept = chosen, setupmod.brought_in(root, server_dir), setupmod.kept_world(root)
        spec.world_source = None if there else kept or self.web.hub.world_source(spec.world)
        try:
            setupmod.world_not_newer(spec)
        except ConfigError as e:
            raise ApiError(400, str(e)) from None
        if b.get("replace_world") is True:
            from . import world
            try:
                world.level_dir(self.m.server_dir)  # (a name it can't use is said now, not as a failed setup)
            except world.WorldError as e:
                raise ApiError(400, str(e)) from None

        def set_up() -> str:
            # In the job: a second click, or a second browser, while a setup runs is refused (busy) before
            # it removes or moves anything the running one uses.
            self.d.setup_without_world = b.get("replace_world") is True and not spec.world
            self.d.setup_not_taken = {k: b[k] for k in (*SENT_ONCE, "replace_world") if b.get(k)}
            # A try before that couldn't be undone is undone first: later, that would go over this one's files (#667).
            self.m.recover()
            setupmod.packs_files_out(root, server_dir)  # (before your own files come: one may be the same as the modpack's)
            self._retry_matches_the_form(b)
            if spec.local_mods:
                self.web.hub.take_staged(spec.local_mods, self.m.mods_dir)
            if spec.client_local:
                from .clientpack import client_dir
                self.web.hub.take_staged(spec.client_local, client_dir(self.m.config))  # friends' own files
            if spec.manual_files and self.m.config.manual_dir:
                self.web.hub.take_staged(spec.manual_files, self.m.config.manual_dir)  # mods downloaded by hand
            self.d.setup_not_taken = {}
            try:
                return "\n".join([self.d.run_setup(spec), *(f"There was a world in the server's folder already: it's kept as {name}."
                                                            for name in spec.kept_worlds),
                                  *(f"There were files in the server's folder that the modpack or the world has too: they're kept as {files}."
                                    for files in [spec.kept_files] if files)])
            except Exception:
                try:
                    setupmod.world_back(root, server_dir, spec)
                except (OSError, ValueError) as e:  # (it's still where it was set aside: the next try finds it there)
                    log.warning("couldn't put the world back in the server's folder: %s", e)
                raise
        return self._job("set up server", set_up)

    def _setup_port(self, spec) -> None:
        """A port another server here (or Craft Conductor itself) has is refused as when making a new server
        (Hub.create); one that wasn't picked by the person moves to a free one."""
        hub = self.web.hub
        other = hub.ports(exclude=self.sid).get(spec.port)
        if other is None and spec.port not in hub.reserved_ports():
            return
        if not spec.port_chosen:
            spec.port = hub.free_port(spec.port)
        elif other is not None:
            raise ApiError(400, f"port {spec.port} is already used by another server here ({other}); pick another")
        else:
            raise ApiError(400, f"Craft Conductor itself uses port {spec.port} (the control panel or friends' downloads); pick another")

    def _with_what_wasnt_taken(self, b: dict) -> dict:
        """The page sends each change to the server's files once. A try that ended before they were touched (one before it
        couldn't be undone) left its changes to the next: they go in with that one's own (#826)."""
        left, b = getattr(self.d, "setup_not_taken", {}), dict(b)

        def texts(of: dict, key: str) -> list[str]:
            return [x for x in found if isinstance(x, str)] if isinstance(found := of.get(key), list) else []
        for key, off in SENT_ONCE.items():
            gone = set(texts(b, off))  # (added in that try, and taken off the form since)
            if more := [x for x in texts(left, key) if not (gone and gone & set(self.web.hub.staged_names(x)))]:
                b[key] = list(dict.fromkeys([*more, *texts(b, key)]))
        noted = (setupmod.noted(self.m.config.root).get("world") or {}).get("world", "")
        if left.get("replace_world") is True and b.get("world") not in (None, "", noted):  # (the first one after all: it stays)
            b["replace_world"] = True
        return b

    def _retry_matches_the_form(self, b: dict) -> None:
        """Trying a failed setup again (#235): the server folder already has what the first try put in it.
        Files of your own taken off the form since (``remove_local``, ``remove_client_local``: their names)
        are taken out, and with ``replace_world`` the world the first try brought in goes (a new world is
        made, or the one now chosen is brought in; what else is in its folder goes in with that one, #693)."""
        from .clientpack import local_jars, own_name

        def names(key: str) -> list[str]:
            given = b.get(key)
            return [n for x in given if isinstance(x, str) and (n := own_name(x, ".jar"))][:500] if isinstance(given, list) else []
        mine = set(self.m.unmanaged_jars())
        for name in names("remove_local"):
            if name in mine:
                (self.m.mods_dir / name).unlink(missing_ok=True)
                log.info("took %s out of the server's mods: it was removed from the setup page", name)
        theirs = {p.name: p for p in local_jars(self.m.config)}
        for name in names("remove_client_local"):
            if name in theirs:
                theirs[name].unlink(missing_ok=True)
        if b.get("replace_world") is True:
            setupmod.forget_world(self.m.config.root, self.m.server_dir)

    # ---------------------------------------------------------------- mods
    def mods(self, q, b) -> dict:
        lk = self.m.lock
        return {
            "loader": self.m.config.server.loader,
            "minecraft": lk.minecraft,
            "installed": [{"key": x.key, "name": x.name, "version": x.version_number, "filename": x.filename,
                           "source": x.source, "dependency_of": x.dependency_of, "channel": x.channel, "manual": x.manual,
                           "datapack": x.datapack}
                          for x in lk.mods],
            "configured": self._configured_with_deps(),
            # friends' mods (the Friends page's players' list): taking a mod off the server asks about them
            "players_mods": [] if self.web.hub.is_single else self.m.config.client.mods,
            # mods held at one build (Change version): key -> its id, and its number once installed
            "held": {k: {"version": pin.version, "number": next((x.version_number for x in lk.mods
                                                                   if x.key == k and x.version_id == pin.version), "")}
                     for k, pin in self.m.config.pins.items()},
            # not installed, and why; the ones only players run can go in players' mods (or are there: "players"). One that was
            # moved there, and has been set to Both or Server since, goes in at the next update (#815)
            "skipped": [{"key": k, "reason": v, "name": lk.client_only.get(k, ""), "client_only": k in lk.client_only}
                        for k, v in lk.skipped.items() if k in self.m.config.client.only or not v.endswith(MOVED)],
            "players_only": self.m.config.client.only,  # moved to players' mods: never on the server
            "players_skip": self.m.config.client.skip,  # set to Server: not in friends' download
            "unmanaged": self.m.unmanaged_jars(),
            "disabled": self.m.disabled_jars(),
            # Craft Conductor's own ping helper, when its file is in the folder (not a mod of the owner's)
            "helper": pinghelper.in_folder(self.m.mods_dir),
            # combinations other people found don't work (conflicts.py; empty until the list exists)
            "known_conflicts": self.web.hub.known_conflicts.matching(
                lk.loader or self.m.config.server.loader, lk.minecraft or "", [s.id for s in self.m.config.mods]),
        }

    @contextlib.contextmanager
    def _let_go(self, jar: Path):
        """Windows doesn't let go of a mod file that's open, and its own error is one with the whole path (#647)."""
        try:
            yield
        except PermissionError as e:
            if getattr(e, "winerror", None) not in (5, 32):
                raise
            log.info("%s is in use: %s", jar.name, e)
            if jar.parent == self.m.mods_dir and self.d.proc and self.d.proc.running:
                raise ApiError(409, f"the server is using {jar.name}: stop the server first") from None
            raise ApiError(409, f"{jar.name} is open in another program (or Windows won't let Craft Conductor change it): "
                                "close it and try again") from None

    def _move_jar(self, jar: Path, dest: Path) -> None:
        """Between the server's mods folder and the players' files (there's none by its name there), whole or not at all."""
        with self._let_go(jar):
            try:
                shutil.move(str(jar), str(dest))
            except OSError:  # (Windows lets one that's open be copied, but not deleted: it was in both)
                if jar.exists():
                    dest.unlink(missing_ok=True)
                raise

    def set_jar(self, q, b) -> dict:
        from .manager import UpgradeError
        action = str(b.get("action", ""))
        if action not in ("enable", "disable", "remove"):
            raise ApiError(400, "unknown action")
        name = str(b.get("name", ""))
        try:
            with self._let_go(self.m.mods_dir / name):
                message = self.m.set_jar(name, action, bool(b.get("off")))
        except UpgradeError as e:
            raise ApiError(400, str(e)) from None
        log.info("%s", message)
        return {"ok": True, "message": message}

    def _modrinth(self) -> ModrinthProvider:
        return self.m.providers.get("modrinth") or ModrinthProvider(self.m.http)

    def _check(self, b, client: bool) -> dict:
        """The instant check for this server's mods (with the players' mods too, for the Friends page)."""
        from . import trial
        loaders = self.m.loader.mod_loaders
        if not loaders:
            return {"ok": True, "mods": [], "conflicts": [], "problems": [], "minecraft": self.m.lock.minecraft}
        mods = [s.id for s in self.m.config.mods if s.source == "modrinth"]
        channels = {s.id: s.channel for s in self.m.config.mods if s.channel}
        if client:
            mods += [x for x in self.m.config.client.mods if not x.startswith("curseforge:")]  # (a Modrinth check)
            channels = {**self.m.config.client.channels, **channels}
        minecraft = self.m.lock.minecraft or (None if self.m.config.server.minecraft == "latest" else self.m.config.server.minecraft)
        provider = self._modrinth()
        channel = self.m.config.updates.mod_channel
        return run_check(self.web.hub, b, lambda progress: trial.check(provider, loaders, minecraft, mods, channel=channel,
                                                                        progress=progress, channels=channels),
                         who=str(b.get("__who") or "owner"))

    def _configured_with_deps(self) -> list[dict]:
        """The mods in craft-conductor.toml, each with the dependencies installed for it (several mods can share one)."""
        lk = self.m.lock
        installed = {x.key: x for x in lk.mods}
        # The entry in friends' mods for the same mod (as craft-conductor.toml names it, or by its
        # project id): removing it from the server asks about that one too.
        players = [] if self.web.hub.is_single else self.m.config.client.mods

        def for_players(*names: str) -> str | None:
            return next((x for x in players if x in names), None)

        out = []
        for spec in self.m.config.mods:
            key, name = f"{spec.source}:{spec.id}", spec.id
            if key not in installed:
                match = next((x for x in [*lk.mods, *lk.players] if (x.source == spec.source and x.project_id == spec.id)
                              or x.listed_as == key), None)
                left = next((k for k, listed in lk.left_out_as.items() if listed == key), None)
                if match:
                    key, name = match.key, match.name
                elif left:  # (left off the server, listed by its slug: one row, with why: #134)
                    key, name = left, lk.client_only.get(left, name)
                elif spec.source in ("modrinth", "curseforge"):
                    try:  # (a slug in craft-conductor.toml)
                        project = (self._modrinth() if spec.source == "modrinth" else self.m.providers["curseforge"]).project(spec.id)
                        key, name = project.key, project.name or spec.id  # (named, not installed yet: #142)
                    except Exception:
                        pass
            deps, todo, seen = [], [key], {key}
            while todo:  # follow each installed mod's own list of what it needs
                mod = installed.get(todo.pop(0))
                for pid in (mod.dependencies if mod else []):
                    dk = f"{mod.source}:{pid}"
                    if dk in installed and dk not in seen:
                        seen.add(dk)
                        d = installed[dk]
                        deps.append({"key": dk, "name": d.name, "source": d.source, "version": d.version_number,
                                     "channel": d.channel, "dependency_of": d.dependency_of,
                                     "for_players": for_players(d.project_id) if d.source == "modrinth" else None})
                        todo.append(dk)
            current = installed.get(key)
            out.append({"source": spec.source, "id": spec.id, "required": spec.required, "key": key,
                        "channel": current.channel if current else (spec.channel or "release"),
                        "version": current.version_number if current else "",
                        "name": current.name if current else name, "deps": deps,
                        "for_players": for_players(*((spec.id, key.split(":", 1)[1]) if spec.source == "modrinth" else (key,)))})
        return out

    def search(self, q, b) -> dict:
        listed = {s.id for s in self.m.config.mods if s.source == "modrinth"}
        return search_mods(self._modrinth(), q, listed, self.m.config.server.loader, self.m.lock.minecraft)

    def add_mod(self, q, b) -> dict:
        source = b.get("source", "modrinth")
        if source not in configmod.MOD_SOURCES:
            raise ApiError(400, "unknown source")
        mod_id = str(b.get("id", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", mod_id):
            raise ApiError(400, "invalid mod id")
        if self.m.config.server.loader == "vanilla":
            # Refused before anything is written: a [[mods]] entry made craft-conductor.toml unusable, and
            # later changes to the server's settings were ignored until it was taken out by hand (#237).
            raise ApiError(400, "a Vanilla server can't run mods: switch it to a server type that does (such as Fabric) first")
        plugins = self.m.loader.mods_folder != "mods"
        if source == "curseforge" and plugins:
            raise ApiError(400, "Paper plugins come from Modrinth or Hangar")
        if source == "hangar" and not plugins:
            raise ApiError(400, "Hangar has Paper plugins, not mods")
        project = self.m.providers[source].project(mod_id)
        if project.server_side == "unsupported":
            if self.web.hub.is_single or plugins:
                raise ApiError(400, f"{project.name} is client-side only")
            # Only players run it: one list for every mod, so it goes in friends' download (Players).
            entry = f"curseforge:{project.id}" if source == "curseforge" else project.slug or project.id
            if not configmod.CLIENT_MOD.fullmatch(entry):  # (the mod site's name for it, written in the config)
                raise ApiError(400, f"{project.name} has a name Craft Conductor can't list")
            early = b.get("channel") if b.get("channel") in ("beta", "alpha") and source == "modrinth" else None
            with configmod._edit_lock:  # (the list as it is now: #746)
                c = configmod.load(self.m.config.root).client
                if entry in c.mods or project.id in c.mods:
                    raise ApiError(409, f"{project.name} only runs on players' computers: it stays with Players")
                configmod.set_client_mods(self.m.config.path, c.mods + [entry], {**c.channels, **({entry: early} if early else {})})
                self.m.reload_config()
            log.info("added %s for players (it only runs on their computers)", project.name)
            return {"ok": True, "name": project.name, "deps": [], "side": "players", "key": project.key}
        if any(s.source == source and s.id in (mod_id, project.id, project.slug) for s in self.m.config.mods):
            raise ApiError(409, f"{project.name} is already listed")
        early = b.get("channel") if b.get("channel") in ("beta", "alpha") else None  # picked with only early builds
        c = self.m.config.client
        names = [f"curseforge:{project.id}"] if source == "curseforge" else [mod_id, project.slug, project.id]
        theirs = [x for x in names if x in c.mods]  # (one of the players' mods)
        if early is None:  # (agreed to there: the choice comes along, #585)
            early = next((c.channels[x] for x in theirs if x in c.channels), None)
        deps = self._list_server_mod(source, project, bool(b.get("required", True)), early, b.get("same_name") is True)
        if theirs:  # (friends keep it, whatever happens to the update that puts it on the server: #627)
            with configmod._edit_lock:  # (the list as it is now: #746)
                c = configmod.load(self.m.config.root).client
                configmod.set_client_mods(self.m.config.path, c.mods, c.channels, kept=theirs)
                self.m.reload_config()
        out = {"ok": True, "name": project.name, "deps": [d["name"] for d in deps], "key": project.key}
        from .browse import environment
        if source == "modrinth" and environment(project.client_side, project.server_side) == "both":
            # What the mod browser also puts in friends' mods: the mod as craft-conductor.toml names it
            # (so each list knows the other has it), and the mods it needs that run on both sides, by
            # their project ids (the ids the installed mods are known by).
            listed = next((s.id for s in reversed(self.m.config.mods) if s.source == "modrinth" and s.id in (project.slug, project.id)),
                          project.id)
            # What it needs has its early builds too, as on the server (#585).
            out["for_players"] = [{"id": listed, "name": project.name, "ids": [project.id, project.slug], "channel": early}] + [
                {"id": d["id"], "name": d["name"], "ids": [d["id"], d["slug"]], "channel": early}
                for d in deps if d.get("source") == "modrinth" and d.get("environment") == "both" and d.get("id")]
        return out

    def _listed_elsewhere(self, source: str, project) -> tuple[str, bool] | None:
        """The other site's name, when the server has this mod from there (two copies would both go in the mods folder,
        #717), and whether that's sure: their slugs are the same, or Modrinth knows CurseForge's file as that mod's. Two
        mods can have the same name."""
        from .mods.base import SOURCE_NAMES, Project, same_project
        other = {"modrinth": "curseforge", "curseforge": "modrinth"}.get(source)
        theirs = frozenset(s.id for s in self.m.config.mods if s.source == other)
        if not theirs:
            return None
        try:
            # (among this server's own: the first one of that name there can be a third mod, #848)
            for x in self.m.lock.mods:
                if x.source == other and same_project(project, Project(other, x.project_id, "", x.name)):
                    same = self.m.providers[other].project(x.project_id)
                    if theirs & {same.id, same.slug}:
                        break
            else:
                same = self.m.providers[other].find_same(project, theirs)
        except (ModError, HttpError) as e:  # (it can't be asked now: no reason to refuse the mod)
            log.info("couldn't check whether %s is here from %s already: %s", project.name, SOURCE_NAMES[other], e)
            return None
        if same is None:
            return None
        sure = bool(project.slug) and project.slug.lower() == same.slug.lower()
        if not sure:
            ours, on_modrinth = (project, same) if source == "curseforge" else (same, project)
            try:
                sha1 = self.m.providers["curseforge"].resolve(ModSpec("curseforge", ours.id, pack=True), self.m.lock.minecraft,
                                                              self.m.loader.mod_loaders, self.m.config.updates.mod_channel).sha1
                known = self._modrinth().identify([sha1] if sha1 else [])
                sure = any(v.get("project_id") == on_modrinth.id for v in known.values())
            except (ModError, HttpError, Unavailable) as e:
                log.info("couldn't compare %s's files on the two sites: %s", project.name, e)
        return SOURCE_NAMES[other], sure

    def _list_server_mod(self, source: str, project, required: bool, early: str | None = None, same_name: bool = False) -> list[dict]:
        """Put a mod in craft-conductor.toml (it's installed with the next update); returns the mods it
        needs, which come along (mod_requirements' answers: name, id, slug, environment...). A mod
        without a build for this server is refused (from Modrinth or CurseForge, #728). ``same_name``: agreed to a second
        one with that name."""
        if (there := self._listed_elsewhere(source, project)) is not None:
            site, sure = there
            if sure:
                raise ApiError(409, f"{project.name} is already listed, from {site}")
            if not same_name:  # (perhaps another mod with that name: asked)
                raise ApiError(409, f"{project.name} is on this server already, from {site}. If this is the same mod, "
                                    "the server won't start with both", confirm="same-name")
        deps = []
        if source in ("modrinth", "curseforge") and self.m.loader.mod_loaders:
            # Only mods that work on this server's Minecraft, and say what comes along with them.
            try:
                req = mod_requirements(self._modrinth(), project.id if source == "modrinth" else project.key,
                                       self.m.loader.mod_loaders, self.m.lock.minecraft, channel=lowest(self.m.config.updates.mod_channel, early),
                                       curseforge=self.m.providers.get("curseforge"))
            except (ModError, HttpError, Unavailable) as e:
                raise ApiError(400, f"couldn't check {project.name}'s required mods: {e}") from e
            if req is not None:
                if not req["compatible"] and self.m.lock.minecraft:
                    if early is None and (only := self._early_only(project, len(req.get("chain") or []) > 1)) is not None:  # (#133)
                        channel, names, takes = only
                        names = names or [project.name]
                        said = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
                        # (the mod itself has a release, but added anyway it takes its newer early build: said)
                        also = f" ({project.name} takes its {channel} builds too)" if takes and project.name not in names else ""
                        raise ApiError(409, f"{said} only {'has' if len(names) == 1 else 'have'} "
                                            f"{channel} builds for Minecraft {self.m.lock.minecraft}{also}", confirm=f"early:{channel}")
                    raise ApiError(400, f"can't add {project.name}: " + (req["reason"] or "no compatible build"))
                deps = req["deps"]
        # The name written to craft-conductor.toml comes from the site's answer (Modrinth allows quote marks in a
        # slug): only a plain name is written, else the project's id, else it's refused.
        ident = next((x for x in (project.slug, project.id) if x and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", x)), None)
        if ident is None:
            raise ApiError(400, f"{project.name} has a name that isn't safe to save, so it can't be added")
        configmod.append_mod(self.m.config.path, ModSpec(source, ident, required=required, channel=early))
        self.m.reload_config()
        log.info("added %s%s", project.name, f" (with {', '.join(d['name'] for d in deps)})" if deps else "")
        return deps

    def _early_only(self, project, has_release: bool) -> tuple[str, list[str], bool] | None:
        """A mod that can't be added with release builds: the early channel (beta, else alpha)
        it and what it needs can be, the mods that only have such builds (the mod itself only when it
        has no release: ``has_release``, what it needs failed), and whether the mod takes an early build
        itself with that channel; None when none can be had."""
        for channel in ("beta", "alpha"):
            try:
                req = mod_requirements(self._modrinth(), project.id if project.source == "modrinth" else project.key,
                                       self.m.loader.mod_loaders, self.m.lock.minecraft, channel=channel, curseforge=self.m.providers.get("curseforge"))
            except (ModError, HttpError, Unavailable):
                return None
            if req is not None and req["compatible"]:
                early = [d["name"] for d in req["deps"] if d.get("channel") not in (None, "release")]
                takes = req.get("channel") not in (None, "release")
                if takes and not has_release:
                    early.insert(0, project.name)
                return channel, early, takes
        return None

    def _browser(self):
        from .browse import Browser
        return Browser(self.m.http, self.m.config.curseforge_api_key)

    def browse_added(self, q, b) -> dict:
        """What the mod browser leaves out: every mod already on the server (picked, or installed
        because another needs it) or in friends' mods (picked for players, or in their download),
        as "source:id" (and "source:slug" where that's how it's listed)."""
        keys = {f"{s.source}:{s.id}" for s in self.m.config.mods}
        for x in self.m.lock.mods:
            keys.add(x.key)
            if x.listed_as:
                keys.add(x.listed_as)
        if not self.web.hub.is_single:
            c = self.m.config.client
            keys |= {x if x.startswith("curseforge:") else f"modrinth:{x}" for x in c.mods}
            if c.enabled and self.m.lock.installed:
                from .clientpack import PackBuilder
                if getattr(self, "_pack_builder", None) is None or self._pack_builder.m is not self.m:
                    self._pack_builder = PackBuilder(self.m)
                try:  # (the Friends page's own list, cached: what players' computers get)
                    pack = self._pack_builder.build(self.web.hub.share_settings()["address"] or "<your address>")
                    keys |= {x["project"] for x in pack.get("mods", []) if x.get("project")}
                except Exception as e:
                    log.info("couldn't list the players' mods for the mod browser: %s", e)
        return {"keys": sorted(keys)}

    def add_many(self, q, b) -> dict:
        """Add the mods ticked in the mod browser."""
        items = b.get("mods")
        if not isinstance(items, list) or not 0 < len(items) <= 100:
            raise ApiError(400, "pick between 1 and 100 mods")
        added, skipped, both, players = [], [], [], []
        down: dict[str, str] = {}  # a site that stopped answering, and what's wrong: it isn't asked for each of the rest (#718)
        for item in items:
            if not isinstance(item, dict):
                continue
            site = str(item.get("source", "modrinth"))
            if site in down:
                skipped.append({"name": item.get("name") or item.get("id"), "reason": down[site], "later": True})
                continue
            try:
                r = self.add_mod(q, {"source": item.get("source", "modrinth"), "id": item.get("id"),
                                     "required": b.get("required", True) is not False, "channel": item.get("channel"),
                                     "same_name": item.get("same_name")})
            except (ApiError, ModError, ConfigError) as e:
                skipped.append({"name": item.get("name") or item.get("id"), "reason": str(e),
                                **({"early": e.confirm[6:]} if getattr(e, "confirm", "").startswith("early:") else {}),
                                **({"same_name": True} if getattr(e, "confirm", "") == "same-name" else {}),
                                **({"later": True} if isinstance(e.__cause__, HttpError) else {})})  # (worth trying again: #835)
                continue
            except HttpError as e:  # (the ones before it are added, and go in friends' mods below as any others)
                down[site] = e.friendly
                skipped.append({"name": item.get("name") or item.get("id"), "reason": e.friendly, "later": True})
                continue
            added.append(r["name"])
            if r.get("side") == "players":
                players.append(r["name"])  # (only runs on players' computers: in friends' download)
            if r.get("for_players"):
                both.append(r["for_players"])
        out = {"ok": True, "added": added, "skipped": skipped, "players": players}
        if both:
            out.update(self._also_for_players(both))
        return out

    def _also_for_players(self, picked: list[list[dict]]) -> dict:
        """Mods picked for the server that run on both sides go in friends' mods too (the players'
        list on the Friends page), with the mods they need that also run on both sides, the way a
        mod picked for players that runs on both sides goes on the server. They're added even while
        the friends' download is off, so they're there when it's switched on. Returns what was added
        (each picked mod with what came along), for the page to say so once."""
        if self.web.hub.is_single or not self.m.loader.mod_loaders or self.m.loader.mods_folder != "mods":
            return {}
        with configmod._edit_lock:  # (the list as it is now: #746)
            announced, on = self._to_players_list(picked)
        if announced is None:
            return {}
        self.web.hub.update_share()
        if not announced:
            return {}
        log.info("added %s to the players' mods too (they run on both sides)", ", ".join(x["name"] for x in announced))
        return {"for_players": announced, "friends_on": on}

    def _to_players_list(self, picked: list[list[dict]]) -> tuple[list[dict] | None, bool]:
        """``_also_for_players``'s change to the list: what was added (None: nothing to change), and whether friends' download is on."""
        c = configmod.load(self.m.config.root).client
        mods, channels = list(c.mods), dict(c.channels)
        announced = []
        for group in picked:
            new = []
            for x in group:
                if not configmod.CLIENT_MOD.fullmatch(x["id"]):
                    continue
                there = next((i for i in (x["id"], *x["ids"]) if i and i in mods), None)  # (one of the players' mods already)
                if there is None:
                    mods.append(x["id"])
                    new.append(x)
                if x["channel"] and (there is None or x is group[0]):  # (early builds agreed to: for players too, #585)
                    channels[there or x["id"]] = lowest(x["channel"], channels.get(there or x["id"]))
            if new:
                announced.append({"name": group[0]["name"], "deps": [x["name"] for x in new if x is not group[0]]})
        if mods == c.mods and channels == c.channels:
            return None, c.enabled
        configmod.set_client_mods(self.m.config.path, mods, channels)
        self.m.reload_config()
        return announced, c.enabled

    def upload_local(self, q, handler) -> dict:
        """A mod jar from this computer ("Local files"). If Modrinth knows it, it becomes a normal
        mod that craft-conductor keeps up to date; otherwise it stays as your own file in mods/."""
        from . import ownfiles
        from .hub import receive
        if handler.headers.get("X-CRAFT-CONDUCTOR") != "1":
            raise ApiError(403, "missing X-CRAFT-CONDUCTOR header")
        name = own_file_name(q.get("filename", ""), "only .jar files can be added as mods", ".jar")
        if name.startswith(pinghelper.PREFIX):
            raise ApiError(400, "that file name is kept for Craft Conductor's own ping helper: rename the file")
        dest, removed, same = self.m.mods_dir / name, None, False
        new = receive(handler, dest.with_name(f".upload-{secrets.token_hex(8)}"), MAX_UPLOAD)  # (that name may be another mod's)
        try:
            theirs = ownfiles.not_yours(self.m, name)
            if theirs is not None:
                dest, sha1 = theirs
                same, removed = sha1 == sha1_file(new), self._removed_mod(name)
                moved = removed is not None and removed.key in self.m.config.client.only  # (to Players)
                if not same and (removed is None or moved):
                    raise ApiError(409, f"a mod on the list, or the modpack, has a file named {name}: rename yours first")
                if same and not dest.exists():  # (a listed mod's that had gone)
                    private.replace(new, dest)
                if same and removed is None:
                    return {"ok": True, "name": name, "managed": True, "already": True}
                if same:  # (back on the list, or on the server too again, and it stays as it is)
                    back = {"ok": True, "name": removed.name, "managed": True}
                    if removed.source != "modrinth":  # (the page mustn't say it was found there)
                        back["already"] = True
                    if moved:
                        self._to_players(removed.key, False, removed.name)
                        if self._removed_mod(name) is None:
                            return back
                    source, ident = (removed.listed_as or removed.key).split(":", 1)
                    try:
                        self.add_mod(q, {"source": source, "id": ident, "required": removed.required, "channel": removed.channel, "same_name": True})
                        return back
                    except (ApiError, ModError, HttpError) as e:
                        log.info("%s can't be put back on the mod list (%s); keeping its file as a local one", removed.name, e)
            if not dest.exists() and dest.with_name(name + backup.OFF).exists():
                raise ApiError(409, f"{name} is in the {dest.parent.name} folder already, switched off: remove or rename that one first")
            if not same:
                with self._let_go(dest):
                    private.replace(new, dest)
        finally:
            new.unlink(missing_ok=True)
        if removed is not None:  # (that file is yours now: the next start doesn't take it off with the mod)
            self.m.lock.mods.remove(removed)
            lockmod.save(self.m.config.root, self.m.lock, touch=False)
        try:
            found = self._modrinth().identify([sha1_file(dest)])
        except Exception:
            found = {}
        version = next(iter(found.values()), None)
        if version:
            try:
                r = self.add_mod(q, {"source": "modrinth", "id": version["project_id"], "same_name": True})  # (this very file)
                dest.unlink(missing_ok=True)  # craft-conductor downloads the right file for each version from now on
                return {"ok": True, "name": r["name"], "managed": True}
            except ApiError as e:
                if e.status == 409 and not e.confirm:  # already one of the server's mods (not: it only has early builds)
                    dest.unlink(missing_ok=True)
                    return {"ok": True, "name": name, "managed": True}
                log.info("%s is on Modrinth but can't be added (%s); keeping it as a local file", name, e)
        log.info("added %s as a local mod (Craft Conductor won't update it)", name)
        return {"ok": True, "name": name, "managed": False}

    def _removed_mod(self, name: str) -> ModFile | None:
        """The mod with this file that was removed or moved to Players, or that came along for one that was: it's there until
        the next start (#646)."""
        off = {x.key for x in self.m.unlisted_mods()}
        return next((x for x in self.m.lock.mods if not x.datapack and x.filename.lower() == name.lower()
                     and {x.key, x.dependency_of} & off), None)

    # ------------------------------------------------------ the modpack it was made from
    def modpack(self, q, b) -> dict:
        cfg = self.m.config
        rec = cfg.modpack
        return {"pack": None if rec is None else {"source": rec.source, "project": rec.project, "version": rec.version,
                                                    "name": rec.name, "loader": cfg.server.loader,
                                                    "loader_version": cfg.server.loader_version}}

    def modpack_check(self, q, b) -> dict:
        """The pack's newer versions; with ``version``, what updating to it would change (asked first)."""
        from . import packupdate
        version = str(b.get("version") or "")
        try:
            return packupdate.preview(self.m, version) if version else packupdate.versions(self.m)
        except (ModError, HttpError) as e:
            raise ApiError(400 if isinstance(e, ModError) else 502, str(e)) from None

    def modpack_update(self, q, b) -> dict:
        from . import packupdate
        version = str(b.get("version") or "")
        if self.m.config.modpack is None:
            raise ApiError(400, "this server wasn't made from a modpack")
        if not re.fullmatch(r"[A-Za-z0-9]{1,10}", version):
            raise ApiError(400, "which version of the pack?")
        return self._job("pack update", packupdate.run, self.d, version)

    def players_mod(self, q, b) -> dict:
        """Move a mod to players' mods (``on``): it comes off the server, even when a server mod lists it
        as required, and stays in the friends' download. ``on: false`` puts it back on the server."""
        key = str(b.get("key", ""))
        if not configmod.PIN_KEY.fullmatch(key):
            raise ApiError(400, "which mod?")
        return {"ok": True, "message": self._to_players(key, b.get("on") is not False)}

    def _to_players(self, key: str, on: bool, name: str = "") -> str:
        from .sides import set_side
        said = set_side(self.m, key, "players" if on else "both", name)
        if on:
            self.m.took_off(key)
        return said

    def mod_side(self, q, b) -> dict:
        """The Mods page's side picker: a server mod on the server only, on both, or for players only."""
        from .sides import SIDES, set_side
        key, side = str(b.get("key", "")), str(b.get("side", ""))
        if not configmod.PIN_KEY.fullmatch(key):
            raise ApiError(400, "which mod?")
        if side not in SIDES:
            raise ApiError(400, "server, both or players?")
        return {"ok": True, "message": self._to_players(key, True) if side == "players" else set_side(self.m, key, side)}

    def remove_mod(self, q, b) -> dict:
        source, mod_id = b.get("source", "modrinth"), str(b.get("id", ""))
        came_with = self._pending_players_deps(mod_id) if source == "modrinth" else []
        if not configmod.remove_mod(self.m.config.path, source, mod_id):
            raise ApiError(404, "not listed in craft-conductor.toml")
        self.m.reload_config()
        self.m.took_off(f"{source}:{mod_id}")
        log.info("removed %s from craft-conductor.toml", b.get("id"))
        return {"ok": True, "players_deps": came_with} if came_with else {"ok": True}

    def _pending_players_deps(self, mod_id: str) -> list[dict]:
        """For a mod not installed yet (so Manage Mods doesn't know what it needs): the mods it needs
        that went in friends' mods with it, and that no other server mod needs, for the page to ask
        about with it (#142). One look at Modrinth, only when it's removed."""
        players = [] if self.web.hub.is_single else self.m.config.client.mods
        if not players or not self.m.loader.mod_loaders:
            return []
        configured = self._configured_with_deps()
        spec = next((s for s in configured if s["source"] == "modrinth" and s["id"] == mod_id), None)
        if spec is None or spec["version"]:
            return []  # (installed: the page has its dependencies)
        try:
            req = mod_requirements(self._modrinth(), mod_id, self.m.loader.mod_loaders, self.m.lock.minecraft,
                                   channel=self.m.config.updates.mod_channel)
        except (ModError, HttpError, Unavailable) as e:
            log.info("couldn't look up what %s needs: %s", spec["name"], e)
            return []
        others = [s for s in configured if s is not spec]
        needed = {s["key"] for s in others} | {d["key"] for s in others for d in s["deps"]}
        out = []
        for d in (req or {}).get("deps") or []:
            entry = next((x for x in players if x and x in (d.get("id"), d.get("slug"))), None)
            key = f"modrinth:{d.get('id')}"
            if entry and d.get("source", "modrinth") == "modrinth" and key not in needed:
                out.append({"key": key, "name": d.get("name") or entry, "for_players": entry})
        return out

    def set_required(self, q, b) -> dict:
        source, mod_id = str(b.get("source", "modrinth")), str(b.get("id", ""))
        # (in place: the mod keeps its early-builds channel and its datapack build)
        if not configmod.set_mod_required(self.m.config.path, source, mod_id, bool(b.get("required"))):
            raise ApiError(404, "not listed in craft-conductor.toml")
        self.m.reload_config()
        return {"ok": True}

    # ------------------------------------------------------ Change version, and the file check
    def mod_versions(self, q, b) -> dict:
        """Every build of a mod for this server's loader (Change version), marked with whether
        it's made for this Minecraft, with the one it's held at and the one installed."""
        cfg, lk = self.m.config, self.m.lock
        minecraft = lk.minecraft or cfg.server.minecraft
        found = list_builds(self.m.providers, str(q.get("key", "")), self.m.loader.mod_loaders, minecraft)
        installed = next((x for x in lk.mods if x.key == found["key"]), None)
        pin = cfg.pins.get(found["key"])
        return {**found, "held": pin.version if pin else None, "installed": installed.version_id if installed else None}

    def pin_mod(self, q, b) -> dict:
        """Hold a mod at a build (``version``), or let it follow the newest again (``version``: null).
        It's installed with the next update, like any change to the mods."""
        key, version = str(b.get("key", "")), b.get("version")
        if not configmod.PIN_KEY.fullmatch(key):
            raise ApiError(400, "that isn't a mod")
        minecraft = self.m.lock.minecraft or self.m.config.server.minecraft
        try:
            configmod.set_pin(self.m.config.path, key, configmod.Pin(str(version), minecraft) if version else None)
        except ConfigError as e:
            raise ApiError(400, str(e)) from None
        self.m.reload_config()
        log.info("%s %s", key, f"held at {version}" if version else "follows the newest build again")
        return {"ok": True}

    def start_filecheck(self, q, b) -> dict:
        """Will the mods start (filecheck.py): what the next update installs, on the server and on
        players' computers, with fixes. In the background (poll GET /api/hub/mods/check?id=...)."""
        from . import filecheck
        # The same mods, settings and files as last time (and not long ago): the same answer, straight away.
        key = self._filecheck_key()
        cached = getattr(self.d, "filecheck_cache", None)
        if cached and cached[0] == key and time.monotonic() - cached[1] < FILECHECK_KEEP:
            return cached[2]

        def work(progress=None):
            result = filecheck.for_server(self.m, progress=progress)
            self.d.filecheck_cache = (key, time.monotonic(), result)
            return result
        if self.web.hub.is_single:
            return work()
        return run_check(self.web.hub, {"background": True}, work, who=str(b.get("__who") or "owner"))

    def _filecheck_key(self) -> tuple:
        from .clientpack import local_jars
        cfg, lk = self.m.config, self.m.lock

        def stamp(path: Path):
            try:
                return path.stat().st_mtime_ns
            except OSError:
                return None
        jars = sorted(self.m.mods_dir.glob("*.jar")) if self.m.mods_dir.is_dir() else []
        return (stamp(cfg.path), lk.updated_at, tuple((p.name, stamp(p)) for p in jars + local_jars(cfg)))

    def upload(self, handler: RequestHandler, q: dict) -> dict:
        """Receive a mod downloaded by hand (for authors who don't let other apps download their
        files). It's matched to the mod waiting for it by CurseForge's checksum, so a renamed
        file works too (by its name when there's no checksum), and saved in the manual-downloads
        folder under the name Craft Conductor expects."""
        if handler.headers.get("X-CRAFT-CONDUCTOR") != "1":
            raise ApiError(403, "missing X-CRAFT-CONDUCTOR header")
        waiting = list((self.d.last_check or {}).get("manual") or [])
        name = safearchive.printable(str(q.get("filename", "")), 100)  # (what it's called on the person's computer)
        if not waiting:
            raise ApiError(400, "Craft Conductor isn't waiting for any mods to be downloaded by hand")
        length = int(handler.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_UPLOAD:
            raise ApiError(413, "file is empty or too large")
        folder = self.m.config.manual_dir
        folder.mkdir(parents=True, exist_ok=True)
        handler._body_read = True
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".upload-")
        digest = hashlib.sha1()
        try:
            with open(fd, "wb") as out:
                remaining = length
                while remaining:
                    chunk = handler.rfile.read(min(1 << 16, remaining))
                    if not chunk:
                        raise ApiError(400, "upload interrupted")
                    digest.update(chunk)
                    out.write(chunk)
                    remaining -= len(chunk)
            sha1 = digest.hexdigest()
            match = (next((x for x in waiting if x.get("sha1") and str(x["sha1"]).lower() == sha1), None)
                     or next((x for x in waiting if not x.get("sha1") and x["filename"] == name), None))
            if match is None:
                if any(x["filename"] == name for x in waiting):
                    raise ApiError(400, f"{name} isn't the file CurseForge lists (its checksum is different): "
                                        "download it again from its link")
                raise ApiError(400, f"{name} isn't one of the mods waiting to be downloaded by hand")
            shutil.move(tmp, folder / match["filename"])
        finally:
            Path(tmp).unlink(missing_ok=True)
        log.info("received %s, downloaded by hand", match["filename"])
        c = self.d.last_check
        if c:
            c["manual"] = [x for x in c.get("manual") or [] if x["filename"] != match["filename"]]
        self.d.manual_arrived()
        return {"ok": True, "name": match["name"], "filename": match["filename"],
                "left": len((self.d.last_check or {}).get("manual") or [])}

    def manual_look(self, q, b) -> dict:
        """The mods this server waits for (setup, or an update), downloaded by hand, found where the
        browser saved them or in ``folder`` (chosen just this time): copied into its manual-downloads
        folder, as if they had been dropped on the panel. The owner's (the computer's own folders)."""
        hub = self.web.hub
        extra = chosen_folder(b.get("folder"))
        waiting = [x for x in (self.d.last_check or {}).get("manual") or [] if x.get("sha1")]
        folder = self.m.config.manual_dir
        out = hub.look_for_hand_downloads(waiting, extra, lambda x: folder / x["filename"])
        if out["found"]:
            got = {x["filename"] for x in out["found"]}
            c = self.d.last_check
            if c:
                c["manual"] = [x for x in c.get("manual") or [] if x["filename"] not in got]
            self.d.manual_arrived()
        return {**out, "left": len((self.d.last_check or {}).get("manual") or [])}

    def stop_manual_wait(self, q, b) -> dict:
        """Stop a setup that's waiting for mods to be downloaded by hand."""
        if not self.d.waiting_for_manual:
            raise ApiError(400, "setup isn't waiting for mods to be downloaded by hand")
        self.d.manual_arrived(stop=True)
        return {"ok": True}

    # ------------------------------------------------------------- players
    def _players(self) -> Players:
        running = self.d.state == "running"
        return Players(self.m.server_dir, self.m.http, self.d.send_command if running else None,
                       self.d.ask_command if running else None)

    def players(self, q, b) -> dict:
        return {**self._players().summary(set(self.d.players)),  # (a copy: players join meanwhile)
                "left": self.d.state == STILL_RUNNING}  # (left running from before: who's on can't be told, #609)

    def players_online(self, q, b) -> dict:
        """The Dashboard's Connected Players card (polled): who is online with their role and ping, the
        player limit, whether the whitelist is on (and its names with ?whitelist=1). Reads files only."""
        now = time.time()
        pings, info = pinghelper.card(self.m, self.d.state == "running", now)
        with self.d.activity.lock:
            joined = dict(self.d.activity.online)   # (when each joined: Minecraft's 0 ms before it has measured them)
        out = self._players().roster(set(self.d.players), pings=pings, whitelist=q.get("whitelist") == "1",
                                     why_no_ping=info["reason"], joined=joined, now=now)
        out["ping"].update(can_turn_on=info["can_turn_on"], on=info["on"])   # (the page asks before turning it on)
        return out

    def broadcast(self, q, b) -> dict:
        """A message to everyone online, through the server's ``say``."""
        try:
            text = broadcast_text(b.get("message"))
        except PlayerError as e:
            log.warning("refused a broadcast from the control panel: %s", e)
            raise ApiError(400, str(e)) from None
        if self.d.state != "running":
            raise ApiError(409, "the server isn't running, so nobody can hear it")
        try:
            self.d.send_command(f"say {text}")
        except ConsoleStuck as e:
            raise ApiError(409, str(e)) from None
        except RuntimeError:  # (stopped just now)
            raise ApiError(409, "the server isn't running, so nobody can hear it") from None
        log.info("broadcast to everyone online (%d characters)", len(text))
        return {"ok": True, "message": "sent to everyone online"}

    def player_activity(self, q, b) -> dict:
        """Who played when (activity.py): the Players page's Player activity."""
        days = q.get("days", "30")
        return {**self.d.activity.summary(int(days) if days.isdigit() else 30),
                "schedule_restart": self.m.config.schedule.restart,
                "schedule_restart_words": self._schedule_info()["schedule_restart_words"]}

    # ------------------------------------------------------ saved mod lists
    def modsets(self, q, b) -> dict:
        from . import modsets
        return {"sets": [{"name": x["name"], "saved": x.get("saved"), "minecraft": x.get("minecraft"),
                          "mods": [m["id"] for m in x["mods"]], "client_mods": x.get("client_mods", [])}
                         for x in modsets.load(self.m.config)]}

    def _modset(self, fn, *args):
        from . import modsets
        try:
            return fn(self.m.config, *args)
        except modsets.ModSetError as e:
            raise ApiError(400, str(e)) from None

    def modset_save(self, q, b) -> dict:
        from . import modsets
        entry = self._modset(modsets.save, str(b.get("name", "")), self.m.lock.minecraft)
        return {"ok": True, "message": f"saved {entry['name']!r} ({len(entry['mods'])} mods)"}

    def modset_restore(self, q, b) -> dict:
        from . import modsets
        if self.d.job:
            raise ApiError(409, f"busy: {self.d.job['name']} is running")
        message = self._modset(modsets.restore, str(b.get("name", "")), self.m.lock.minecraft)
        self.m.reload_config()
        log.info("mod list %s", message)
        return {"ok": True, "message": message}

    def modset_delete(self, q, b) -> dict:
        from . import modsets
        if not self._modset(modsets.delete, str(b.get("name", ""))):
            raise ApiError(404, "no such list")
        return {"ok": True}

    def modset_import(self, q, b) -> dict:
        from . import modsets
        entry = b.get("set")
        if not isinstance(entry, dict):
            raise ApiError(400, "choose a mod list file saved from Craft Conductor")
        entry = self._modset(modsets.add, entry)
        return {"ok": True, "message": f"loaded {entry['name']!r} ({len(entry['mods'])} mods)"}

    def make_modpack(self, q, b) -> dict:
        """What a modpack made from this server's mods holds, in the chosen format (makepack.py)."""
        from . import makepack
        try:
            return makepack.contents(self.m, str(q.get("format", "")))
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        except HttpError as e:
            raise ApiError(502, f"couldn't ask the mod sites: {e.friendly}") from None

    def make_modpack_file(self, fmt: str) -> tuple[str, bytes]:
        from . import makepack
        try:
            return makepack.build(self.m, fmt)
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        except HttpError as e:
            raise ApiError(502, f"couldn't ask the mod sites: {e.friendly}") from None

    def modset_export(self, name: str) -> dict:
        from . import modsets
        entry = next((x for x in modsets.load(self.m.config) if x["name"] == name), None)
        if entry is None:
            raise ApiError(404, "no such list")
        return entry

    # ------------------------------------------------------ world tools
    def _running_proc(self):
        if not (self.d.proc and self.d.proc.running and self.d.state == "running"):
            raise ApiError(409, "start the server first: these use the server's own commands")
        return self.d.proc

    def world_tools(self, q, b) -> dict:
        from . import worldtools
        chunky = any("chunky" in (x.name or "").lower() for x in self.m.lock.mods)
        state = self.d.state
        if state != "running" or not self.d.proc:
            return {"running": False, "left": state == STILL_RUNNING, "chunky": chunky}
        proc = self.d.proc
        return {"running": True, "left": False, "rules": worldtools.read_rules(proc, self.m.lock.minecraft), "border": worldtools.border_size(proc),
                "chunky": chunky, "progress": worldtools.chunky_progress(proc.tail(300)) if chunky else None}

    def world_rule(self, q, b) -> dict:
        from . import worldtools
        try:
            message = worldtools.set_rule(self._running_proc(), str(b.get("rule", "")), str(b.get("value", "")).lower())
        except ValueError as e:
            raise ApiError(400, str(e))
        log.info("game rule: %s", message)
        return {"ok": True, "message": message}

    def world_border(self, q, b) -> dict:
        from . import worldtools
        try:
            diameter, x, z = int(b.get("diameter", 0)), int(b.get("x", 0)), int(b.get("z", 0))
        except (TypeError, ValueError):
            raise ApiError(400, "use whole numbers") from None
        try:
            message = worldtools.set_border(self._running_proc(), diameter, x, z)
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        log.info("%s", message)
        return {"ok": True, "message": message}

    def world_chunky(self, q, b) -> dict:
        from . import worldtools
        if not any("chunky" in (x.name or "").lower() for x in self.m.lock.mods):
            raise ApiError(400, "add the Chunky mod first")
        proc = self._running_proc()
        action = str(b.get("action", ""))
        try:
            if action == "start":
                try:
                    radius, x, z = int(b.get("radius", 0)), int(b.get("x", 0)), int(b.get("z", 0))
                except (TypeError, ValueError):
                    raise ValueError("use whole numbers") from None
                message = worldtools.chunky_start(proc, radius, x, z)
            elif action in worldtools.CHUNKY_ACTIONS:
                proc.send(worldtools.CHUNKY_ACTIONS[action])
                message = f"pre-generation: {action}"
            else:
                raise ApiError(400, "unknown action")
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        log.info("%s", message)
        return {"ok": True, "message": message}

    # ------------------------------------------------------- web map
    def _webmap_builds(self) -> tuple[str, dict]:
        """The Minecraft version the maps are for (the installed one, or a new install's target),
        and for each map whether Modrinth has a build for it on this server's loader (True or
        False; None when that couldn't be checked). Cached: see webmap.Availability."""
        cfg = self.m.config
        try:
            version = self.m.lock.minecraft or (self.m.mojang.latest_release() if cfg.server.minecraft == "latest"
                                                else cfg.server.minecraft)
        except (HttpError, KeyError):
            version = ""
        return version, self._webmaps.check(self._modrinth(), self.m.loader.mod_loaders, version, cfg.updates.mod_channel)

    def webmap(self, q, b) -> dict:
        """BlueMap or Dynmap (webmap.py): which one, its port, whether it answers, its address.
        With none added, also which ones Modrinth has a build of for this server."""
        from . import webmap
        from .cli import lan_ip
        loader = self.m.lock.loader or self.m.config.server.loader
        kind = webmap.installed(self.m.lock.mods)
        listed = webmap.installed(self.m.config.mods)
        out = {"kind": kind, "listed": listed, "maps": {k: v["name"] for k, v in webmap.MAPS.items()},
               "running": self.d.state in ("running", STILL_RUNNING)}
        if not (kind or listed):  # (only when the Add buttons are to be shown)
            version, builds = self._webmap_builds()
            out.update(minecraft=version, available=builds, runs_mods=bool(self.m.loader.mod_loaders))
        if kind:
            port = webmap.port(self.m.server_dir, kind, loader)
            ip = lan_ip()
            out.update(name=webmap.MAPS[kind]["name"], port=port, answers=webmap.answers(port),
                       configured=webmap.config_file(self.m.server_dir, kind, loader).exists(),
                       local_url=f"http://localhost:{port}/", lan_url=f"http://{ip}:{port}/" if ip else None,
                       accepted=webmap.download_accepted(self.m.server_dir, loader) if kind == "bluemap" else True)
        return out

    def webmap_add(self, q, b) -> dict:
        from . import webmap
        kind = str(b.get("kind", ""))
        if kind not in webmap.MAPS:
            raise ApiError(400, "pick BlueMap or Dynmap")
        other = webmap.installed(self.m.config.mods)
        if other and other != kind:
            raise ApiError(409, f"this server already has {webmap.MAPS[other]['name']}: one web map is enough")
        if not other:  # (adding the one that's already listed is add_mod's "already listed")
            name = webmap.MAPS[kind]["name"]
            if not self.m.loader.mod_loaders:
                raise ApiError(400, f"{name} needs a server that runs mods or plugins, and this one runs plain Minecraft")
            version, builds = self._webmap_builds()
            if builds[kind] is False:
                raise ApiError(400, f"{name} has no {self.m.loader.name} build for Minecraft {version} yet, so it can't be added")
        return self.add_mod(q, {"source": "modrinth", "id": webmap.MAPS[kind]["project"], "required": False})

    def webmap_accept(self, q, b) -> dict:
        """The user's OK for BlueMap to download Minecraft's textures from Mojang."""
        from . import webmap
        loader = self.m.lock.loader or self.m.config.server.loader
        try:
            webmap.accept_download(self.m.server_dir, loader)
        except webmap.WebMapError as e:
            raise ApiError(400, str(e)) from None
        if self.d.state == "running" and self.d.proc:
            self.d.send_command("bluemap reload")  # (it starts drawing without a restart)
        log.info("BlueMap may download Minecraft's textures now")
        return {"ok": True}

    def webmap_port(self, q, b) -> dict:
        from . import webmap
        kind = webmap.installed(self.m.lock.mods)
        if not kind:
            raise ApiError(400, "add a web map first")
        try:
            new = int(b.get("port", 0))
        except (TypeError, ValueError):
            raise ApiError(400, "the port must be a number") from None
        props = read_properties(self.m.server_dir / "server.properties")
        taken = set(self.web.hub.ports().keys()) | {number(props, "server-port", 25565)} | self.web.hub.reserved_ports()
        try:
            message = webmap.set_port(self.m.server_dir, kind, self.m.lock.loader or self.m.config.server.loader, new, taken)
        except webmap.WebMapError as e:
            raise ApiError(400, str(e)) from None
        log.info("%s", message)
        return {"ok": True, "message": message}

    # ------------------------------------------------- playit.gg tunnel
    def tunnel(self, q, b) -> dict:
        from . import tunnel
        status = self.d.tunnel_check(force=q.get("now") == "1")
        return {"address": self.m.config.tunnel_address, "status": status,
                "agent": tunnel.agent_running() if status else None,
                "status_page": tunnel.STATUS_PAGE, "download": tunnel.DOWNLOAD}

    # ------------------------------------- how friends outside join (reach.py)
    def reach(self, q, b) -> dict:
        """The way friends outside your home join (playit.gg, port forwarding, or only at home), the
        ports to forward, and why the server counts as reachable from the internet (the owner's)."""
        from . import reach, tunnel
        from .cli import lan_ip
        hub = self.web.hub
        props = read_properties(self.m.server_dir / "server.properties")
        bedrock = self.bedrock({}, {})
        state = reach.read_state(self.m.config.state_dir)
        return {"way": self.m.config.reach_way, "port": number(props, "server-port", 25565),
                "bedrock": {"on": bool(bedrock["supported"] and bedrock["geyser"]), "port": bedrock["port"],
                            "ports": bedrock["ports"], "wanted": state.get("bedrock_port")},
                "reachable": hub.why_reachable(self.d), "whitelist_on": props.get("white-list", "false") == "true",
                "running": self.d.state == "running", "lan_ip": lan_ip(), "upnp": hub.upnp_settings()["enabled"],
                "tunnel_address": self.m.config.tunnel_address, "range": list(reach.OPEN_RANGE),
                "playit": hub.playit_status(), "router_risks": reach.ROUTER_RISKS,
                "playit_downsides": reach.PLAYIT_DOWNSIDES, "whitelist_warning": reach.WHITELIST_OFF_WARNING,
                "status_page": tunnel.STATUS_PAGE, "any_port": self.web.risk("any-port")}

    def set_reach(self, q, b) -> dict:
        """Choose how friends outside join. Port forwarding gets a port picked by Craft Conductor
        (reach.OPEN_RANGE: not 25565, nobody else's), for Bedrock players too when Geyser is on;
        Router (UPnP) and the Windows Firewall rule then use those. A server that becomes reachable
        gets its whitelist on (when it was made with that rule)."""
        from . import reach
        from .properties import write_properties
        way = str(b.get("way", ""))
        if way not in reach.WAYS:
            raise ApiError(400, "choose playit.gg, port forwarding, or only friends at home")
        hub = self.web.hub
        props_path = self.m.server_dir / "server.properties"
        port = number(read_properties(props_path), "server-port", 25565)
        bedrock = self.bedrock({}, {})
        message = {"playit": "Friends outside join through playit.gg", "home": "Only friends on your network can join",
                   "forward": "Friends outside join through the port on your router"}[way]
        chosen = b.get("port")
        if way == "forward" and chosen not in (None, ""):
            # (the owner picks it: only when they switched that rule off, Craft Conductor settings → Advanced)
            if not b.get("__any_port"):
                raise ApiError(403, "choosing the port yourself is switched off (Craft Conductor settings → Advanced)")
            try:
                chosen = int(chosen)
            except (TypeError, ValueError):
                raise ApiError(400, "the port is a number from 1024 to 65535") from None
            if not 1024 <= chosen <= 65535:
                raise ApiError(400, "the port is a number from 1024 to 65535")
            if chosen in hub.taken_ports(exclude=self.sid):
                raise ApiError(409, f"port {chosen} is used by another server or by Craft Conductor")
            if chosen != port:
                if self.d.state != "stopped" or self.d.job:
                    raise ApiError(409, "stop the server first: it gets a new port")
                write_properties(props_path, {"server-port": str(chosen)})
                log.info("the server now uses port %s (chosen by hand), to forward on the router", chosen)
            port = chosen
        if way == "forward":
            taken = hub.taken_ports(exclude=self.sid)
            new_port = port if (reach.in_open_range(port) or chosen not in (None, "")) and port not in taken else None
            new_udp = None
            if bedrock["supported"] and bedrock["geyser"] and not (reach.in_open_range(bedrock["port"]) and bedrock["port"] not in taken):
                new_udp = hub.pick_open_port(exclude=self.sid, udp=True)
            if new_port is None or new_udp is not None:
                if self.d.state != "stopped" or self.d.job:
                    raise ApiError(409, "stop the server first: it gets a new port")
            if new_port is None:
                new_port = hub.pick_open_port(exclude=self.sid)
                while new_port == new_udp:  # (Minecraft's TCP and Bedrock's UDP: kept apart, to be clear)
                    new_port = hub.pick_open_port(exclude=self.sid)
                write_properties(props_path, {"server-port": str(new_port)})
                log.info("the server now uses port %s, to forward on the router", new_port)
            message = f"Forward TCP port {new_port} on your router to this computer"
            if new_udp is not None:
                reach.write_state(self.m.config.state_dir, bedrock_port=new_udp)
                written = reach.set_geyser_port(self.m.server_dir, new_udp)
                # (a line of its own: the page translates a message line by line, #549)
                message += "\n" + f"Bedrock players use UDP port {new_udp}" + ("" if written else " (from the server's second start)")
        configmod.set_value(self.m.config.path, "reach", "way", json.dumps(way))
        self.m.reload_config()
        hub.whitelist_when_reachable()
        if hub.upnp_settings()["enabled"]:  # (the router gets the new port, or takes back one no longer wanted)
            threading.Thread(target=hub.upnp_sync, daemon=True, name="upnp").start()
        log.info("%s", message)
        return {**self.reach({}, {}), "ok": True, "message": message}

    # ------------------------------------------- Bedrock players (Geyser)
    BEDROCK_LOADERS = ("fabric", "quilt", "neoforge", "paper", "purpur")

    def bedrock(self, q, b) -> dict:
        """Whether Bedrock players (phones, tablets, consoles, Windows) can join through Geyser, and
        the port they use (UDP; Geyser's config says, 19132 until it's written)."""
        from .reach import geyser_port, geyser_ports
        loader = self.m.lock.loader or self.m.config.server.loader
        ids = {s.id.lower() for s in self.m.config.mods}
        port = geyser_port(self.m.server_dir)
        # (every port to forward: with Bedrock's new connection method, TCP and a second UDP one too, #211)
        ports = [{"port": p, "protocol": proto} for p, proto in geyser_ports(self.m.server_dir) or [(port, "UDP")]]
        return {"supported": loader in self.BEDROCK_LOADERS, "geyser": "geyser" in ids, "floodgate": "floodgate" in ids,
                "installed": any(x.name.lower().startswith("geyser") for x in self.m.lock.mods), "port": port,
                "ports": ports, "minecraft": self.m.lock.minecraft}

    def bedrock_check(self, q, b) -> dict:
        """Preflight both bridge mods, including explicitly offered early builds."""
        if not self.bedrock({}, {})["supported"]:
            raise ApiError(400, "this server type doesn't support Geyser")
        version = self.m.lock.minecraft or self.m.planner().current_version()
        provider = self._modrinth()
        mods = []
        for slug in ("geyser", "floodgate"):
            project = provider.project(slug)
            channel = provider.best_channels([project.id], self.m.loader.mod_loaders, version)[project.id]
            if channel == "unknown":
                raise ApiError(502, f"couldn't check {project.name}; try again in a moment")
            if channel is None:
                raise ApiError(400, f"{project.name} has no {self.m.loader.name} build for Minecraft {version}")
            req = mod_requirements(provider, project.id, self.m.loader.mod_loaders, version, channel=channel)
            if not req["compatible"]:
                raise ApiError(400, req["reason"])
            mods.append({"id": slug, "name": project.name, "source": "modrinth", "channel": channel})
        return {"mods": mods, "minecraft": version}

    # ------------------------------------------- friends asking to join
    def join_requests(self, q, b) -> dict:
        props = read_properties(self.m.server_dir / "server.properties")
        return {"requests": list(self.web.hub.join_requests.get(self.sid, [])),
                "whitelist_on": props.get("white-list", "false") == "true"}

    def answer_join_request(self, q, b) -> dict:
        from .players import REQUEST_NAME_RE
        name = str(b.get("name", "")).strip()
        if not REQUEST_NAME_RE.fullmatch(name):
            raise ApiError(400, "that isn't a Minecraft name")
        message = f"ignored {name}"
        if b.get("allow") is True:
            self._check_updating()
            if self.web.hub.reading_players(self.d):  # (as in player_action; the request stays, #597)
                raise ApiError(409, "the server is starting; try again in a moment")
            self._check_left_running()
            message = self._players().act("whitelist-add", name)
            log.info("let %s in (whitelist)", name)
        self.web.hub.answer_join_request(self.sid, name)
        return {"ok": True, "message": message}

    def player_action(self, q, b) -> dict:
        if self.web.hub.reading_players(self.d):
            # Editing the JSON files now could race with the server starting up.
            raise ApiError(409, "the server is starting; try again in a moment")
        action = str(b.get("action", ""))
        through_playit = self.m.config.reach_way == "playit" or bool(self.m.config.tunnel_address)
        if action == "ban-ip" and through_playit and not re.fullmatch(r"[0-9A-Fa-f:.]{2,45}", str(b.get("name", "")).strip()):
            # (by name, the server bans the address the player came from: through playit.gg, this computer's)
            raise ApiError(400, "players who join through playit.gg all come from this computer's address, so banning "
                                "a player's IP would shut out everyone who joins through it, and you too. Ban the name instead")
        warned = action == "whitelist-off" and self._whitelist_off(b.get("whitelist_off_ok") is True)
        message = self._players().act(action, str(b.get("name", "")), b.get("reason"))
        if action in ("whitelist-on", "whitelist-off"):
            self._whitelist_changed(action == "whitelist-on", warned)
        log.info("players: %s", message)
        return {"ok": True, "message": message}

    # ------------------------------------------------------------- friends
    def _invite_links(self) -> dict:
        """The invite links for friends on this network (local) and for everyone else (internet):
        craft-conductor's invite page with the invite after the #. Each invite carries the share
        certificate's fingerprint, so friends' craft-conductor only ever talks to this computer (over HTTPS)."""
        c = self.m.config.client
        if not c.link_works(time.time()):
            return {}  # (none yet, expired or stopped: nothing that would work to hand out)
        from .cli import lan_ip
        from .join import Invite
        hub = self.web.hub
        share, fp = hub.share_settings(), hub.share_fingerprint()
        name = server_name(read_properties(self.m.server_dir / "server.properties"))
        lan = lan_ip()
        out = {"local": Invite(lan, share["port"], c.token, fp).page_link(name) if lan else None, "internet": None}
        if share["address"]:
            out["internet"] = Invite(share["address"].strip("[]"), share["port"], c.token, fp).page_link(name)
        bedrock = self.bedrock({}, {})
        if bedrock["supported"] and bedrock["geyser"]:
            from .join import INVITE_PAGE
            from urllib.parse import urlencode
            # Java and download tunnels are TCP; never advertise them as a Bedrock UDP endpoint.
            for kind, host in (("local", lan), ("internet", share["address"].strip("[]"))):
                out[f"bedrock_{kind}"] = (INVITE_PAGE + "#bedrock?" + urlencode({
                    "host": host, "port": bedrock["port"], "name": name.strip()[:60],
                })) if host else None
        return out

    def upload_client_jar(self, q, handler) -> dict:
        """One of your own mod files for players (e.g. a mod that isn't on Modrinth)."""
        from .clientpack import client_dir
        from .hub import receive
        if handler.headers.get("X-CRAFT-CONDUCTOR") != "1":
            raise ApiError(403, "missing X-CRAFT-CONDUCTOR header")
        name = own_file_name(q.get("filename", ""), "only .jar files can be added for players", ".jar")
        folder = client_dir(self.m.config)
        folder.mkdir(parents=True, exist_ok=True)
        with self._let_go(folder / name):
            receive(handler, folder / name, MAX_UPLOAD)
        log.info("added %s for players", name)
        return {"ok": True, "name": name}

    def remove_client_jar(self, q, b) -> dict:
        from .clientpack import local_jars
        jar = next((p for p in local_jars(self.m.config) if p.name == str(b.get("name", ""))), None)
        if jar is None:
            raise ApiError(404, "no such file")
        with self._let_go(jar):
            jar.unlink()
        log.info("removed %s for players", jar.name)
        return {"ok": True}

    def client_jar_to_server(self, q, b) -> dict:
        """Put back on the server: a file of your own moved to players' mods goes back to the server's
        mods folder (#236), as a mod site's mod does with Put back on the server."""
        from .clientpack import local_jars
        jar = next((p for p in local_jars(self.m.config) if p.name == str(b.get("name", ""))), None)
        if jar is None:
            raise ApiError(404, "no such file")
        if self.m.loader.mods_folder != "mods":
            raise ApiError(400, "this server doesn't run mods")
        dest = self.m.mods_dir / jar.name
        if dest.exists() or dest.with_name(dest.name + ".disabled").exists():
            raise ApiError(409, f"the server's mods folder already has {jar.name}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._move_jar(jar, dest)
        log.info("moved %s from players' mods back to the server's mods", jar.name)
        return {"ok": True, "message": f"{jar.name} is back on the server (from its next start), and out of your friends' download"}

    def server_jar_to_players(self, q, b) -> dict:
        """A file of your own in the server's mods folder, for players only (Manage Mods → Players): it
        goes to friends' own files, as the fix after it stopped the server does."""
        from .clientpack import JAR_NAME, client_dir
        name = str(b.get("name", ""))
        if not JAR_NAME.fullmatch(name) or name not in self.m.unmanaged_jars():
            raise ApiError(404, "no such file")
        folder = client_dir(self.m.config)
        if (folder / name).exists():
            raise ApiError(409, f"friends' download already has {name}")
        folder.mkdir(parents=True, exist_ok=True)
        self._move_jar(self.m.mods_dir / name, folder / name)
        log.info("moved %s from the server's mods to players' mods", name)
        return {"ok": True, "message": f"{name} is for players now: off the server (from its next start), in your friends' download"}

    def post_to_discord(self, q, b) -> dict:
        """Post this server's invite to a Discord channel (the links come from here, not the page)."""
        from .discord import SNOWFLAKE, invite_message
        from .properties import read_properties
        hub = self.web.hub
        if hub.is_single:
            raise ApiError(400, "posting to Discord needs `craft-conductor start` (the server list)")
        bot = hub.discord()
        if bot is None:
            raise ApiError(400, "set up the Discord bot first")
        if not self.m.config.client.enabled:
            raise ApiError(400, "turn on the friends' download first")
        self._not_while_broken()
        guild, channel = str(b.get("guild", "")), str(b.get("channel", ""))
        if not (SNOWFLAKE.fullmatch(guild) and SNOWFLAKE.fullmatch(channel)):
            raise ApiError(400, "pick a Discord server and channel")
        if channel not in {c["id"] for c in bot.channels(guild)}:
            raise ApiError(400, "that channel isn't in that Discord server")
        wanted = [x for x in (b.get("links") or ["internet"])
                  if x in ("internet", "local", "bedrock_internet", "bedrock_local")]
        if not self.m.config.client.link_works(time.time()):
            raise ApiError(400, "the invite links have expired or were stopped; make new links first")
        links = {k: v for k, v in self._invite_links().items() if k in wanted and v}
        if not links:
            raise ApiError(400, "there's no invite link to post yet"
                           + ("; set your internet address (or use your public IP) first" if "internet" in wanted else ""))
        name = server_name(read_properties(self.m.server_dir / "server.properties"), self.d.server_id)
        text, embed = invite_message(str(b.get("message", "")), name, self.m.lock.minecraft or "", links,
                                     expires=self.m.config.client.expires)
        r = bot.post(channel, text, embed)
        hub.remember_discord_channel(guild, channel)
        log.info("posted the friends' invite to Discord")
        return {"ok": True, **r}

    # ------------------------------------------------------ performance
    def performance(self, q, b) -> dict:
        """How fast the server keeps up (TPS/MSPT), measured now and then while someone looks."""
        from . import perf
        d, lk = self.d, self.m.lock
        if getattr(d, "meter", None) is None:
            d.meter = perf.Meter()
        loader = lk.loader or self.m.config.server.loader
        command = perf.command_for(loader, lk.minecraft or "")
        state = d.state
        current = d.meter.sample(d.proc, loader, lk.minecraft or "") if state == "running" and command else None
        status, words = perf.verdict(current["tps"] if current else None)
        spark = any("spark" in (x.name or "").lower() for x in lk.mods)
        urls = [u for line in (d.proc.tail(300) if d.proc else []) for u in perf.SPARK_URL.findall(line)]
        return {"supported": bool(command), "running": state == "running", "left": state == STILL_RUNNING, "current": current,
                "status": status, "words": words, "samples": list(d.meter.samples),
                "spark": spark, "spark_url": urls[-1] if urls else None}

    def lag_status(self, q, b) -> dict:
        from . import lagfinder
        f = self.d.lag
        return {"finder": f.to_dict() if f else None, "report": lagfinder.load_report(self.m.config)}

    def start_lag_finder(self, q, b) -> dict:
        """Look for what's making the server lag: 30 seconds of Minecraft's profiler, then the world's files."""
        if not (self.d.proc and self.d.proc.running):
            raise ApiError(409, "start the server first")
        if self.d.lag is not None and self.d.lag.state == "running":
            raise ApiError(409, "already looking; it takes about half a minute")
        self.d.find_lag()
        return {"ok": True}

    def stop_lag_finder(self, q, b) -> dict:
        f = self.d.lag
        if f is None or f.state != "running":
            raise ApiError(404, "nothing is being looked at")
        f.cancel.set()
        return {"ok": True}

    def spark_profile(self, q, b) -> dict:
        """Profile the server for 30 seconds with the spark mod (power users): the report's link
        appears in the console and on the Dashboard."""
        if not any("spark" in (x.name or "").lower() for x in self.m.lock.mods):
            raise ApiError(400, "add the spark mod first (Mods → Download mods → spark)")
        if not (self.d.proc and self.d.proc.running):
            raise ApiError(409, "start the server first")
        self.d.proc.send("spark profiler start --timeout 30")
        return {"ok": True, "message": "profiling for 30 seconds; the report's link appears here and in the console"}

    # ------------------------------------------------------ Check my setup
    def _doctor_checks(self, firewall: bool = True):
        """Check my setup's lines. ``firewall``: Windows Firewall's too (reading its rules takes seconds)."""
        from . import doctor
        hub = self.web.hub
        info = hub.self_update_info()
        share = None if hub.is_single else hub.share_status()
        return doctor.run(self.m, self.d.state, share=share,
                          self_update={"available": True, **info} if info else None,
                          # (the router check is for a server set to Open a port on my router: UPnP forwards only those)
                          upnp=hub.upnp_status() if not hub.is_single and self.m.config.reach_way == "forward" else None,
                          firewall=self._firewall(share) if firewall else None)

    def _firewall_ports(self, share: dict | None) -> list[dict]:
        """What should get through Windows Firewall: the Minecraft port (Java listens on it) and
        the friends' download (Craft Conductor itself), when it's on."""
        import sys
        from .java import JavaError
        props = read_properties(self.m.server_dir / "server.properties")
        port = number(props, "server-port", 25565)
        try:
            java = self.m.java.choose(self.m.lock.java_major or 8).binary if self.m.lock.installed else None
        except (JavaError, OSError):
            java = None
        ports = [{"port": port, "label": f"{props.get('motd') or self.d.server_id or 'server'} (Minecraft)", "program": java}]
        bedrock = self.bedrock({}, {})
        if bedrock["supported"] and bedrock["geyser"]:  # (Bedrock players come in through Geyser, in the same Java)
            from .reach import geyser_ports
            label = f"{props.get('motd') or self.d.server_id or 'server'} (Bedrock)"
            for p, proto in geyser_ports(self.m.server_dir) or [(bedrock["port"], "UDP")]:
                if (p, proto) != (port, "TCP"):
                    ports.append({"port": p, "label": label, "program": java, "protocol": proto})
        if self.m.config.client.enabled and share and share.get("running") and share.get("port"):
            ports.append({"port": int(share["port"]), "label": "friends' downloads", "program": sys.executable})
        return ports

    def _firewall(self, share: dict | None, fresh: bool = False) -> dict | None:
        from . import firewall, upnp
        if not firewall.available():
            return None
        state = firewall.read(fresh=fresh)
        if not state:
            return None
        out = firewall.assess(state, upnp._lan_address(), self._firewall_ports(share))
        out["old_rules"] = self._old_firewall_rules(state)
        return out

    def _old_firewall_rules(self, state: dict | None) -> list[dict]:
        """Craft Conductor's own rules for ports that no server here, and not the friends' download, uses."""
        from . import firewall
        in_use = self.web.hub.taken_ports()  # (Minecraft's, Bedrock's, the friends' download...)
        return [r for r in firewall.own_rules(state) if r["port"] not in in_use]

    def doctor(self, q, b) -> dict:
        from dataclasses import asdict
        from .doctor import BAD, OK, Check
        checks = self._doctor_checks()
        if (st := self.d.tunnel_check()) and st["status"] != "stopped":
            checks.append(Check("tunnel", "playit.gg tunnel", OK if st["status"] == "ok" else BAD, st["words"],
                                "" if st["status"] == "ok" else "playit.gg is an outside service: check its program runs here and status.playit.gg."))
        return {"checks": [asdict(c) for c in checks]}

    def doctor_internet(self, q, b) -> dict:
        """Ask an outside service to connect to the server's port (only when asked to)."""
        from dataclasses import asdict
        from . import doctor
        from . import reach
        port = number(read_properties(self.m.server_dir / "server.properties"), "server-port", 25565)
        if self.m.config.reach_way == "playit" or self.m.config.tunnel_address:
            # (friends join through playit.gg's address: testing this home's address told them nothing, #308)
            return asdict(doctor.playit_internet_check(self.m.config.tunnel_address, port))
        check = doctor.internet_check(self.m.http, port, self.d.state in ("running", STILL_RUNNING))
        if check.status == doctor.OK:  # (remembered: it can be reached from the internet, so its whitelist goes on)
            reach.write_state(self.m.config.state_dir, port_test={"port": port, "ok": True, "at": int(time.time())})
            self.web.hub.whitelist_when_reachable("Check my setup reached it from the internet")
        return asdict(check)

    def doctor_fix(self, q, b) -> dict:
        """Check my setup's fix buttons: each does one small, safe thing (and says what it did)."""
        from . import backup, doctor
        from .properties import write_properties
        action = str(b.get("action", ""))
        if action not in doctor.FIXES:
            raise ApiError(400, "unknown fix")
        # (the firewall's rules are read for its own buttons only: a Start pressed meanwhile was refused for the EULA, #842)
        offered = {c.action for c in self._doctor_checks(firewall=action.startswith("firewall"))}
        if action not in offered:
            raise ApiError(409, "that's already fine: press Check again")
        if action in ("eula", "port", "server-ip", "online-mode"):  # (they write the server's files)
            self._check_left_running()
            self._check_updating()
        props = self.m.server_dir / "server.properties"
        hub = self.web.hub
        if action == "eula":
            if b.get("accept") is not True:
                raise ApiError(400, "accept the EULA first")
            (self.m.server_dir / "eula.txt").write_text("# accepted in Craft Conductor's Check my setup\neula=true\n")
            message = "EULA accepted"
        elif action == "java":
            major = self.m.lock.java_major or 8
            return {**self._job(f"install Java {major}", lambda: f"installed {self.m.java.install(major).release}"),
                    "message": f"Downloading Java {major}: it shows on the Dashboard"}
        elif action == "memory":
            from .setup import total_ram_gb
            gb = max(1, int((total_ram_gb() or 4) - 3))
            configmod.set_value(self.m.config.path, "server", "memory", json.dumps(f"{gb}G"))
            self.m.reload_config()
            message = f"The server gets {gb} GB from its next start"
        elif action == "prune-backups":
            gone = backup.prune(self.m.config.backups.dir, doctor.KEEP_WHEN_FULL, asked=True)
            message = f"Deleted {len(gone)} old backup(s); the newest {doctor.KEEP_WHEN_FULL} are kept"
        elif action == "port":
            if self.d.state != "stopped":  # (starting, too: it has its port from the settings it started with, #612)
                raise ApiError(409, "stop the server first")
            port = hub.free_port(number(read_properties(props), "server-port", 25565) + 1)
            write_properties(props, {"server-port": str(port)})
            message = f"The server now uses port {port}" + ("" if port == 25565 else f": friends connect with your address followed by :{port}")
        elif action == "server-ip":
            write_properties(props, {"server-ip": ""})
            message = "server-ip is empty now: the server uses every address this computer has from its next start"
        elif action == "online-mode":
            write_properties(props, {"online-mode": "true"})
            message = "Accounts are checked again from the next start"
        elif action == "public-ip":
            ip = hub.public_ip()
            s = hub.share_settings()
            hub.save_share(s["port"], ip)
            message = f"Friends outside your home now get {ip}"
        elif action == "firewall-clean":
            if b.get("__local") is not True:
                raise ApiError(403, "that only works in a browser on the server's own computer")
            from . import firewall
            old = self._old_firewall_rules(firewall.read(fresh=True))  # (read again now: only what is still unused and ours)
            if not old:
                raise ApiError(409, "there are no old rules any more: press Check again")
            try:
                firewall.remove([r["name"] for r in old])
            except firewall.FirewallError as e:
                raise ApiError(400, str(e)) from None
            message = "Removed from Windows Firewall: " + "; ".join(r["name"] for r in old)
        elif action == "firewall":
            # (Windows' administrator prompt shows on this computer: only someone at it can answer)
            if b.get("__local") is not True:
                raise ApiError(403, "that only works in a browser on the server's own computer")
            from . import firewall
            ports = self._firewall_ports(None if hub.is_single else hub.share_status())
            own_java = self.m.java.dir.resolve()

            def ours(program: str | None) -> str | None:  # (only Craft Conductor's own Java is unblocked)
                return program if program and own_java in Path(program).resolve().parents else None
            try:
                firewall.let_through([{**p, "unblock": ours(p["program"])} for p in ports])
            except firewall.FirewallError as e:
                raise ApiError(400, str(e)) from None
            after = self._firewall(None if hub.is_single else hub.share_status(), fresh=True)  # (said only once it's so)
            shut = [p["port"] for p in (after or {}).get("ports", []) if not p["allowed"]] if after and after.get("on") else []
            if shut:
                raise ApiError(400, "Windows still doesn't let port " + ", ".join(map(str, shut)) + " through: "
                                    "see Windows Security → Firewall → Advanced settings → Inbound Rules")
            message = "Windows Firewall lets port " + ", ".join(str(p["port"]) for p in ports) + " through now"
        else:  # upnp
            self.web.hub_api._upnp_consent(True, b)
            st = hub.upnp_sync(True)
            if st["error"]:
                raise ApiError(400, f"your router didn't do it: {st['error']}")
            message = "Your router forwards the ports now"
        log.info("check my setup: %s", message)
        return {"ok": True, "message": message}

    def problem_fix(self, q, b) -> dict:
        """The Dashboard's "What went wrong" buttons (only the ones it offered)."""
        problem = self.d.shown_problem
        kind = str(b.get("kind", ""))
        if kind == "dismiss":
            self.d.problem = None
            return {"ok": True, "message": "Dismissed"}
        offered = [a for a in (problem or {}).get("actions", []) if a.get("kind") == kind]
        if not offered:
            raise ApiError(409, "that's not on offer any more")
        action = offered[0] if len(offered) == 1 else next((a for a in offered if a.get("filename") == b.get("filename")), None)
        if action is None:
            raise ApiError(400, "which one?")
        if kind in ("end-left", "end-left-now"):  # (a Minecraft left running from before)
            return {**self._job("stop", self.d.end_left_running, kind == "end-left-now"), "message": "Stopping it: this can take a minute"}
        if kind in ("eula", "port", "server-ip"):
            if kind == "eula" and b.get("accept") is not True:
                raise ApiError(400, "accept the EULA first")
            message = self.doctor_fix(q, {"action": kind, "accept": True})["message"]
        elif kind == "memory-up":
            from .doctor import server_memory_gb
            total = setupmod.total_ram_gb() or 0
            now = server_memory_gb(self.m.config.server.memory)
            gb = int(min(now + 2, max(now, total - 3))) if total else int(now + 2)
            if gb <= now:
                raise ApiError(400, f"this computer ({total:.0f} GB) has no more to give: use fewer mods or a lower view distance")
            configmod.set_value(self.m.config.path, "server", "memory", json.dumps(f"{gb}G"))
            self.m.reload_config()
            message = f"The server gets {gb} GB from its next start"
        elif kind == "java-auto":
            configmod.set_value(self.m.config.path, "java", "version", json.dumps("auto"))
            self.m.reload_config()
            message = "Craft Conductor picks the Java version Minecraft needs from the next start"
        elif kind == "add-mod":
            added, back = self._add_missing(q, problem, action.get("mods") or [action])
            names, kept = ", ".join(added), ", ".join(back)
            if not added:
                message = f"Put back with the next start: {kept}"
            elif len(added) == 1:  # (written out: the page translates each line)
                message = (f"Added {names}: it's installed with the next update check or start\nPut back with the next start: {kept}"
                           if back else f"Added {names}: it's installed with the next update check or start")
            else:
                message = (f"Added {names}: they're installed with the next update check or start\nPut back with the next start: {kept}"
                           if back else f"Added {names}: they're installed with the next update check or start")
        elif kind == "remove-mod":
            mf = next((m for m in self.m.lock.mods if m.filename == action["filename"]), None)
            if mf is None:
                raise ApiError(409, "it's not installed any more")
            # the mod itself, and the picked mods that need it: those only once the person knows it (#622), and the ones that
            # are off the list already and still there, as the server didn't start without them (#661)
            going = [e for e in self._configured_with_deps() if e["key"] == mf.key or any(dep["key"] == mf.key for dep in e.get("deps", []))]
            asking = self.m.asking_for(mf.key) - {e["key"] for e in going}
            unlisted = [m for m in self.m.unlisted_mods() if m.key in asking]
            needers = [*(e["name"] for e in going if e["key"] != mf.key), *(m.name for m in unlisted)]
            if needers and b.get("with_needers") is not True:
                names = ", ".join(needers)
                raise ApiError(409, f"{mf.name} is needed by {names}, so removing it removes that mod too. Continue?" if len(needers) == 1 else
                               f"{mf.name} is needed by {names}, so removing it removes those mods too. Continue?", confirm="needed-by")
            removed = [e["id"] for e in going if configmod.remove_mod(self.m.config.path, e["source"], e["id"])]
            self.m.reload_config()
            if going:
                self.m.took_off(*(e["key"] for e in going))
            again = self.m.take_off_again(mf.key) if unlisted or not removed else False
            if not removed and not again:
                raise ApiError(409, f"{mf.name} isn't in the mod list: remove it on the Mods page")
            message = f"{mf.name} is off the list already: it's gone at the next start" if not removed else \
                f"Removed {', '.join(removed)}: it's gone at the next update check or start"
        elif kind == "players-only":
            mf = next((m for m in self.m.lock.mods if m.filename == action["filename"]), None)
            if mf is None:
                raise ApiError(409, "it's not installed any more")
            message = self._to_players(mf.key, True, mf.name)
        elif kind == "disable-jar":
            from .manager import UpgradeError
            self._check_updating()
            try:
                with self._let_go(self.m.mods_dir / action["filename"]):
                    message = self.m.set_jar(action["filename"], "disable")
            except UpgradeError as e:
                raise ApiError(400, str(e)) from None
        elif kind == "jar-to-players":  # (a file of your own: it goes to the friends' own files)
            from .clientpack import JAR_NAME, client_dir
            self._check_updating()
            name = action["filename"]
            if not JAR_NAME.fullmatch(name) or name not in self.m.unmanaged_jars():
                raise ApiError(409, f"there's no {name} of your own in the mods folder any more")
            folder = client_dir(self.m.config)
            if (folder / name).exists():
                raise ApiError(409, f"friends' download already has {name}")
            folder.mkdir(parents=True, exist_ok=True)
            self._move_jar(self.m.mods_dir / name, folder / name)
            log.info("moved %s from the server's mods to players' mods", name)
            message = f"{action['name']} is off the server and in your friends' download (Friends → players' mods)"
        elif kind == "ping-off":   # (Craft Conductor's own ping helper to blame: the player_ping setting off)
            configmod.set_value(self.m.config.path, "players", "ping", "false")
            self.m.reload_config()
            message = "Ping is off: Craft Conductor takes its helper off the server at the next start"
        else:  # backups: the page opens them
            return {"ok": True, "message": ""}
        now = self.d.problem
        if now is None or now.get("time") == problem.get("time"):  # (another one that came up meanwhile stays)
            self.d.problem = {**problem, "fixed": message}
        log.info("what went wrong: %s", message)
        return {"ok": True, "message": message}

    def _add_missing(self, q, problem: dict, mods: list[dict]) -> tuple[list[str], list[str]]:
        """Get every mod Minecraft said is missing: (the names added to the mod list, the names of the ones installed
        already whose file is gone from the mods folder: put back). When one can't be had, that's said, and the
        Dashboard goes on offering only what's still missing."""
        from .explain import missing_problem
        gone = self.m.gone_mods()
        added, back, left, why = [], [], [], ""
        for mod in mods:
            try:
                here = next((m for m in gone if _is_mod(m, mod["id"], mod["name"])), None)
                if here is None:
                    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}", mod["id"]):  # (it's in the address asked)
                        raise ApiError(400, "invalid mod id")
                    project = self.m.providers["modrinth"].project(mod["id"])
                    here = next((m for m in gone if m.key == project.key), None)
                if here is not None:
                    self.d.put_back.add(here.key)
                    back.append(here.name)
                    continue
                if not any(s.source == "modrinth" and s.id in (mod["id"], project.id, project.slug) for s in self.m.config.mods):
                    self.add_mod(q, {"source": "modrinth", "id": mod["id"]})  # (listed: it only has to go in)
                self.d.add_missing = True
                added.append(project.name)
            except (ApiError, ModError, HttpError) as e:
                left.append(mod)
                why = why or str(e)
        if left:
            if added or back:
                self.d.problem = {**problem, **missing_problem([{"line": problem.get("evidence", ""), **m} for m in left]), "time": time.time()}
            raise ApiError(400, f"couldn't add {', '.join(m['name'] for m in left)} ({why}): look for it in Download mods")
        return added, back

    def doctor_report(self) -> bytes:
        from . import doctor
        from .desktop import log_path
        return doctor.report_zip(self.m, self._doctor_checks(), log_path())

    # ------------------------------------------- playing on this computer too
    def play_here_info(self, q, b) -> dict:
        """What running the server and the game on one computer needs (the page warns first)."""
        from .setup import suggested_memory_gb, total_ram_gb
        cfg = self.m.config
        mem = cfg.server.memory
        server_gb = suggested_memory_gb() if mem == "auto" else int(mem[:-1]) / (1024 if mem.endswith("M") else 1)
        props = read_properties(self.m.server_dir / "server.properties")
        total = total_ram_gb()
        return {"installed": self.m.lock.installed, "system_gb": round(total, 1) if total else None,
                "cpus": os.cpu_count() or 1, "server_gb": round(server_gb, 1), "game_gb": cfg.client.memory_gb,
                "mods": len(self.m.lock.mods), "max_players": number(props, "max-players", 20)}

    def play_here(self, q, b) -> dict:
        """Set up this computer's Minecraft for this server (the friends' page, pointed at
        localhost), and open it. Only from a browser on this computer (LOCAL_ONLY)."""
        from .clientpack import PackBuilder
        from . import joinui
        if not self.m.lock.installed:
            raise ApiError(400, "the server isn't installed yet")
        port = read_properties(self.m.server_dir / "server.properties").get("server-port", "25565") or "25565"
        try:
            pack = PackBuilder(self.m).build("localhost" if port == "25565" else f"localhost:{port}")
        except ModError as e:
            raise ApiError(400, str(e))
        if pack.get("problems"):  # (as for friends: not until Minecraft would start with these mods)
            raise ApiError(409, "Minecraft wouldn't start with these mods yet: " + pack["problems"][0]["text"] +
                           "\nFix it in Manage Mods (Mods page) first.")
        pages = self.web.hub.__dict__.setdefault("_play_pages", {})  # (as in sp_install)
        old = pages.get(f"server:{self.sid}")
        if old is not None and old.show(pack):  # already open: that page again, with the server's mods as they are now
            return {"ok": True, "url": old.url}
        ui = joinui.JoinUI(None, pack=pack, http=self.m.http)
        url = ui.start()
        self.web.hub._play_ui = pages[f"server:{self.sid}"] = ui

        def run():
            try:
                ui.wait()
            finally:
                ui.stop()
        threading.Thread(target=run, daemon=True, name="play-here").start()
        threading.Thread(target=opener.open_url, args=(url,), daemon=True).start()
        return {"ok": True, "url": url}

    def _invite_link(self) -> str | None:
        links = self._invite_links()
        return links.get("internet") or links.get("local")

    def client(self, q, b) -> dict:
        from .clientpack import local_jars
        c = self.m.config.client
        hub = self.web.hub
        preview, error = None, None
        if c.enabled and self.m.lock.installed:
            from .clientpack import PackBuilder
            if getattr(self, "_pack_builder", None) is None or self._pack_builder.m is not self.m:
                self._pack_builder = PackBuilder(self.m)
            try:
                share = hub.share_settings()
                preview = self._pack_builder.build(share["address"] or "<your address>")
            except Exception as e:
                error = str(e)
        works = c.link_works(time.time())
        mod_details = []
        modrinth_mods = [x for x in c.mods if not x.startswith("curseforge:")]
        if modrinth_mods:
            try:
                projects = self._modrinth().projects(modrinth_mods)
                by_name = {}
                for p in projects.values():
                    by_name[p.get("id", "")] = p
                    by_name[p.get("slug", "")] = p
                mod_details = [{"slug": slug, "id": (by_name.get(slug) or {}).get("id", ""),
                                "name": (by_name.get(slug) or {}).get("title") or slug, "source": "modrinth"}
                               for slug in modrinth_mods]
            except (ModError, HttpError):
                mod_details = [{"slug": slug, "id": "", "name": slug, "source": "modrinth"} for slug in modrinth_mods]
        cf_mods = [x for x in c.mods if x.startswith("curseforge:")]
        if cf_mods:  # (a CurseForge modpack's mods for players)
            from . import curseforgepack
            names = curseforgepack.names(self.m.http, self.m.config.curseforge_api_key, cf_mods)
            mod_details += [{"slug": x, "id": x.split(":", 1)[1], "name": names.get(x) or x, "source": "curseforge"}
                            for x in cf_mods]
        return {
            "available": not hub.is_single,
            "enabled": c.enabled, "mods": c.mods, "mod_details": mod_details, "memory_gb": c.memory_gb,
            "mods_on_server": self._players_mods_on_server(c.mods),
            "link": self._invite_link() if c.enabled else None,
            "links": self._invite_links() if c.enabled else {},
            # How long the links work: shared links can't be single-use, so they expire instead.
            "expires": c.expires or None, "expired": bool(c.enabled and c.token and not works),
            "link_days": c.link_days, "link_day_choices": list(configmod.LINK_DAYS),
            "share": hub.share_status() if not hub.is_single else None,
            "pack": preview, "pack_error": error,
            # mods held at one build (Change version): key -> its id, and its number in the players' download
            "held": {k: {"version": pin.version, "number": next((x.get("version", "") for x in (preview or {}).get("mods", [])
                                                                   if x.get("project") == k and x.get("version_id") == pin.version), "")}
                     for k, pin in self.m.config.pins.items()},
            "loader": self.m.config.server.loader, "minecraft": self.m.lock.minecraft or "",
            "local_mods": [p.name for p in local_jars(self.m.config)],
        }

    def _players_mods_on_server(self, slugs: list[str]) -> list[str]:
        """Which of the mods picked for players are also among the server's own mods."""
        listed = {s.id for s in self.m.config.mods if s.source == "modrinth"}
        return [x for x in slugs if x in listed]

    def _also_on_server(self, slugs: list[str], channels: dict[str, str] | None = None) -> tuple[list[dict], list[dict]]:
        """Mods picked for players that run on both sides (Modrinth's environment tags) are also
        added to the server's own mods, with what they need, the way any server mod is. Returns
        what was added (with its dependencies) and what couldn't be (with why). Mods that only
        run on players' computers, and ones the server already has, are left as they are."""
        from .browse import environment
        added, skipped = [], []
        if not self.m.loader.mod_loaders or self.m.loader.mods_folder != "mods":
            return added, skipped  # (plain Minecraft, or plugins: players need nothing)
        provider = self._modrinth()
        for slug in slugs:
            try:
                project = provider.project(slug)
            except (ModError, HttpError):
                continue  # (the download's own check says what's wrong with it)
            if environment(project.client_side, project.server_side) != "both":
                continue
            if any(s.source == "modrinth" and s.id in (slug, project.id, project.slug) for s in self.m.config.mods):
                continue
            try:  # (with the early builds agreed to for players, #165)
                deps = self._list_server_mod("modrinth", project, required=project.server_side == "required",
                                             early=(channels or {}).get(slug))
            except ApiError as e:
                skipped.append({"name": project.name, "reason": str(e)})
                continue
            added.append({"name": project.name, "deps": [d["name"] for d in deps]})
        return added, skipped

    def save_client(self, q, b) -> dict:
        if self.web.hub.is_single:
            raise ApiError(400, "friend downloads need `craft-conductor start` (the server list)")
        path = self.m.config.path
        c = self.m.config.client
        from .clientpack import checked_link_days, make_link, renew_link
        if "enabled" in b:
            configmod.set_value(path, "client", "enabled", "true" if b["enabled"] is True else "false")
            if b["enabled"] is True and (not c.token or (c.expires and c.expires <= time.time())):
                make_link(path, c.link_days)  # (switched on again after the old link ran out: a new one)
        if "link_days" in b:
            try:
                if c.link_works(time.time()):
                    renew_link(path, b["link_days"])  # this link, from now
                else:  # (a stopped or expired link stays stopped: only new links get it)
                    configmod.set_value(path, "client", "link_days", str(checked_link_days(b["link_days"])))
            except ConfigError as e:
                raise ApiError(400, str(e)) from None
        if "mods" in b:
            mods, was = b["mods"], b.get("was", [])  # (was: the list the page changed)
            if not isinstance(mods, list) or not isinstance(was, list) or not all(isinstance(x, str) and configmod.CLIENT_MOD.fullmatch(x)
                                                                                  for x in mods + was):
                raise ApiError(400, "mods must be a list of Modrinth project names (or curseforge:<project id>)")
            asked = b.get("channels") or {}  # (mods added with Show beta/alpha builds: their early builds are agreed to)
            if not isinstance(asked, dict) or not all(isinstance(k, str) and configmod.CLIENT_MOD.fullmatch(k) and v in ("beta", "alpha")
                                                      for k, v in asked.items()):
                raise ApiError(400, "channels must be mod names with beta or alpha")
            with configmod._edit_lock:
                c = configmod.load(self.m.config.root).client
                before = list(c.mods)
                if "was" in b:  # (only what the page changed: what was put on the list, or taken off, since then stays so, #746)
                    mods = [x for x in before if x in mods or x not in was] + [x for x in mods if x not in was]
                mods = list(dict.fromkeys(mods))
                channels = {k: v for k, v in {**c.channels, **asked}.items() if k in mods}
                configmod.set_client_mods(path, mods, channels)
                self.m.reload_config()
            also, skipped = self._also_on_server([x for x in mods if x not in before and not x.startswith("curseforge:")], channels)
            drop = b.get("remove_from_server")
            if drop is not None:  # "remove it from the server too": a mod that's no longer on the players' list
                if not isinstance(drop, list) or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", x)
                                                         for x in drop):
                    raise ApiError(400, "remove_from_server must be a list of mod names")
                configured = self._configured_with_deps() if drop else []
                removed = set()
                for x in drop:
                    if x not in mods and configmod.remove_mod(path, "modrinth", x):
                        removed.add(x)
                        log.info("removed %s from the server's mods too (it left the players' list)", x)
                # The mods only they needed that are in friends' mods too: the page asks about those next.
                kept = [s for s in configured if not (s["source"] == "modrinth" and s["id"] in removed)]
                needed = {s["key"] for s in kept} | {d["key"] for s in kept for d in s["deps"]}
                players_deps = {d["for_players"]: d["name"] for s in configured if s["source"] == "modrinth" and s["id"] in removed
                                for d in s["deps"] if d["for_players"] in mods and d["key"] not in needed}
        if "memory_gb" in b:
            try:
                memory = int(b["memory_gb"])
            except (TypeError, ValueError):
                raise ApiError(400, "memory must be a number") from None
            if not 1 <= memory <= 32:
                raise ApiError(400, "memory must be between 1 and 32 GB")
            configmod.set_value(path, "client", "memory_gb", str(memory))
        self.m.reload_config()
        self.web.hub.update_share()
        log.info("friend download settings saved")
        out = self.client(q, {})
        if "mods" in b:
            out.update(also_on_server=also, server_skipped=skipped)  # (this save's doing; the page says so once)
            if b.get("remove_from_server") is not None:
                out["players_deps"] = [{"id": k, "name": v} for k, v in players_deps.items()]
        return out

    def _players_problems(self) -> list[dict]:
        """What would stop players' Minecraft with the mods they get (the friends' download's own
        check), so that no invite goes out until it's fixed."""
        if not (self.m.config.client.enabled and self.m.lock.installed):
            return []
        from .clientpack import PackBuilder
        if getattr(self, "_pack_builder", None) is None or self._pack_builder.m is not self.m:
            self._pack_builder = PackBuilder(self.m)
        try:
            share = self.web.hub.share_settings()
            return self._pack_builder.build(share["address"] or "<your address>").get("problems") or []
        except Exception as e:  # (can't tell: the Friends page says why)
            log.info("couldn't check the players' mods: %s", e)
            return []

    def _not_while_broken(self) -> None:
        problems = self._players_problems()
        if problems:
            raise ApiError(409, "players' Minecraft wouldn't start with these mods yet: " + problems[0]["text"] +
                           "\nFix it in Manage Mods (Mods page) first, then send the invite.")

    def new_client_link(self, q, b) -> dict:
        from .clientpack import make_link
        self._not_while_broken()
        try:
            make_link(self.m.config.path, b.get("days", self.m.config.client.link_days))
        except ConfigError as e:
            raise ApiError(400, str(e)) from None
        self.m.reload_config()
        self.web.hub.update_share()
        log.info("made a new invite link; the old one no longer works")
        return self.client(q, {})

    def stop_client_link(self, q, b) -> dict:
        """Stop the invite link now, without making a new one (friends who set up keep playing)."""
        from .clientpack import stop_link
        if not self.m.config.client.token:
            raise ApiError(404, "there's no invite link to stop")
        stop_link(self.m.config.path)
        self.m.reload_config()
        self.web.hub.update_share()
        log.info("stopped the invite link; it no longer works")
        return self.client(q, {})

    def client_search(self, q, b) -> dict:
        from .loaders import LOADERS
        loaders = LOADERS[self.m.config.server.loader].mod_loaders
        if not loaders or LOADERS[self.m.config.server.loader].mods_folder != "mods":
            return {"results": []}  # vanilla, or Paper: players join with plain Minecraft
        query = q.get("q", "").strip()
        if not query and q.get("top") != "1":
            return {"results": []}
        minecraft = self.m.lock.minecraft or (
            None if self.m.config.server.minecraft == "latest" else self.m.config.server.minecraft)
        provider = self._modrinth()
        results = provider.search(query, loaders, limit=20, index="relevance" if query else "downloads",
                                  side="client", minecraft=minecraft)
        listed = set(self.m.config.client.mods)
        for r in results:
            r["listed"] = r["id"] in listed or r["slug"] in listed
        if not minecraft:
            return {"results": results}
        # Players' mods follow the server's release channel.
        return keep_buildable(provider.best_channels([r["id"] for r in results], loaders, minecraft), results,
                              early=self.m.config.updates.mod_channel != "release")

    # ------------------------------------------------------------- backups
    def backups(self, q, b) -> dict:
        from . import areas, snapshots
        checks = areas.load_checks(self.m.config.backups.dir)
        notes = snapshots.listing(self.m.config.backups.dir)
        out = []
        for p in reversed(backup.list_backups(self.m.config.backups.dir)):
            about = backup.about(p) or {}  # (none: made before backups said what they hold, so everything)
            out.append({"name": p.name, "size": p.stat().st_size, "time": p.stat().st_mtime, "check": checks.get(p.name),
                        **notes.get(p.name, {}), "holds": about.get("holds"), "locked": about.get("locked") or []})
        return {"backups": out}

    def cloud_backups(self, q, b) -> dict:
        """This server's copies in the cloud: on or off, how each new backup's copy is going, and
        what's there (listed only when asked: it asks the cloud, a second or two)."""
        from .cloud import CloudError
        cloud, c = self.web.hub.cloud, self.m.config.backups
        out = {"connected": cloud.connected(), "label": cloud.label() if cloud.connected() else "", "on": c.cloud,
               "keep": c.cloud_keep, "problem": cloud.problem, "copies": cloud.statuses(self.m.config.root)}
        if out["connected"] and q.get("list"):
            try:
                out["backups"] = cloud.backups(self.m.config.root, fresh=q.get("list") == "fresh")
            except CloudError as e:
                out["error"] = str(e)
        return out

    def cloud_copy(self, q, b) -> dict:
        """Copy one of the backups here to the cloud now (one that wasn't, or didn't work)."""
        cloud = self.web.hub.cloud
        if not cloud.connected():
            raise ApiError(400, "no cloud is connected: Craft Conductor settings → Folders → Cloud backups")
        path = self._backup_path(b)
        cloud.queue(self.m.config.root, path, self.m.config.backups.cloud_keep)
        return {"ok": True}

    def cloud_fetch(self, q, b) -> dict:
        """Download a backup from the cloud into this server's backups (then Restore… as any other)."""
        from .cloud import CloudError
        cloud = self.web.hub.cloud
        name = str(b.get("name") or "")
        if not cloud.connected():
            raise ApiError(400, "no cloud is connected")

        def run():
            try:
                path = cloud.fetch(self.m.config.root, name, self.m.config.backups.dir)
            except CloudError as e:
                raise RuntimeError(f"{name} wasn't downloaded: {e}") from None
            return f"downloaded {path.name} from {cloud.label()}"
        return self._job("download backup", run)

    def backup_changes(self, q, b) -> dict:
        """What rolling back to a backup would undo (what changed since it was made), and what it leaves as it is."""
        from . import snapshots
        path = self._backup_path(q)
        note = snapshots.load(path)
        return {"snapshot": note is not None, "undo": snapshots.undone_by(path, self.m) if note is not None else None,
                "stays": snapshots.left_as_is(path, self.m)}

    def _backup_path(self, b) -> Path:
        name = str(b.get("name", ""))
        path = self.m.config.backups.dir / name
        if Path(name).name != name or not name.endswith(backup.SUFFIX) or not path.is_file():
            raise ApiError(404, "no such backup")
        return path

    def _level(self) -> str:
        return read_properties(self.m.server_dir / "server.properties").get("level-name") or "world"

    def check_backup(self, q, b) -> dict:
        """Read a whole backup to make sure it can be restored."""
        from . import areas
        path = self._backup_path(b)
        level = self._level()

        def run():
            r = areas.check(path.parent, path.name, level)
            if not r["ok"]:
                raise RuntimeError(f"{path.name} doesn't look right: {r['detail']}")
            return f"{path.name} is fine: {r['detail']}"
        return self._job("check backup", run)

    def restore_area(self, q, b) -> dict:
        """Put back one area of the world from a backup (after backing up what's there now)."""
        from . import areas, snapshots
        path = self._backup_path(b)
        if self.d.state != "stopped":
            raise ApiError(409, "stop the server before putting an area back")
        try:
            coords = [int(b.get(k)) for k in ("x1", "z1", "x2", "z2")]
        except (TypeError, ValueError):
            raise ApiError(400, "the corners are whole numbers (x and z, from F3 in the game)") from None
        if any(abs(c) > 30_000_000 for c in coords):
            raise ApiError(400, "those coordinates are outside the world")
        dimension = str(b.get("dimension", "overworld"))
        level = self._level()
        try:
            areas.dimension_dir(level, dimension)
        except areas.AreaError as e:
            raise ApiError(400, str(e)) from None
        if max(abs(coords[2] - coords[0]), abs(coords[3] - coords[1])) >= areas.MAX_BLOCKS:
            raise ApiError(400, f"put back at most {areas.MAX_BLOCKS} × {areas.MAX_BLOCKS} blocks at a time")

        def run():
            before = backup.create(self.m.server_dir, self.m.config.backups.dir, "before-putting-an-area-back",
                                   self.m.config.backups.exclude)
            snapshots.record(before, self.m)
            r = areas.restore_area(path, self.m.server_dir, level, dimension, *coords,
                                   state_dir=self.m.config.state_dir, kept=before.name)
            return (f"put back {r['chunks']} chunk(s) from {path.name}; what was there is in the backup {before.name}")
        return self._job("put back an area", run)

    def create_backup(self, q, b) -> dict:
        label = re.sub(r"[^A-Za-z0-9_-]", "_", str(b.get("label") or "manual"))[:40]
        return self._job("backup", self.d.backup_now, label)

    # ---------------------------------------------------------- open folder
    FOLDERS = ("server", "files", "world", "mods", "config", "logs", "crash", "backups", "exports", "manual", "java",
               "old-java")

    def folder(self, what: str) -> Path:
        """One of the server's folders, by name (never an arbitrary path)."""
        cfg, sd = self.m.config, self.m.server_dir
        if what == "world":
            from . import world
            return world.level_dir(sd)  # (never outside the server: level-name is checked)
        paths = {"server": cfg.root, "files": sd, "mods": self.m.mods_dir, "config": sd / "config", "logs": sd / "logs",
                 "crash": sd / "crash-reports", "backups": cfg.backups.dir, "exports": self.exports_dir,
                 "manual": cfg.manual_dir, "java": self.m.java.dir, "old-java": cfg.state_dir / "java",
                 "reports": cfg.state_dir / "logs"}
        if what not in paths:
            raise ApiError(400, "unknown folder")
        return paths[what]

    def open_folder(self, q, b) -> dict:
        from . import opener
        where = self.folder(str(b.get("what", "")))
        if not where.exists():
            if str(b.get("what")) in ("world", "logs", "crash", "java", "old-java"):
                raise ApiError(404, f"{where} doesn't exist yet (it appears once the server has run)")
            where.mkdir(parents=True, exist_ok=True)
        if not opener.open_path(where):
            raise ApiError(500, f"couldn't open a file manager; the folder is {where}")
        return {"ok": True, "path": str(where)}

    def save_config(self, q, b) -> dict:
        """Save a mod's config file (the previous version is kept in .craft-conductor/config-backups/)."""
        text = b.get("text")
        if not isinstance(text, str):
            raise ApiError(400, "nothing to save")
        modified = b.get("modified")
        result = configs.write(self.m.server_dir, self.m.config.state_dir / "config-backups", str(b.get("path", "")),
                               text, float(modified) if isinstance(modified, (int, float)) else None)
        log.info("saved %s", b.get("path"))
        return {**result, "running": bool(self.d.proc and self.d.proc.running)}

    def betas(self, q, b) -> dict:
        try:
            versions = self.m.mojang.betas()
        except Exception as e:
            raise ApiError(502, f"couldn't load Minecraft's beta versions: {e}") from None
        return {"betas": versions, "current": self.m.lock.minecraft,
                "copies": not self.web.hub.is_single}

    def test_beta(self, q, b) -> dict:
        """Try a beta Minecraft on a copy of this server; the server itself isn't touched."""
        from . import transfer
        hub = self.web.hub
        if hub.is_single:
            raise ApiError(400, "testing betas needs `craft-conductor start` (the server list)")
        version = str(b.get("version", ""))
        if version not in self.m.mojang.betas():
            raise ApiError(400, "pick one of the beta versions in the list")
        name = server_name(read_properties(self.m.server_dir / "server.properties"), self.sid)

        def prepare(root: Path) -> None:
            path = root / configmod.CONFIG_NAME
            configmod.set_value(path, "server", "minecraft", json.dumps(version))
            configmod.hold_loader(path, "")  # (a modpack's build is for its own Minecraft: the beta's newest)
            for key in ("source", "project", "version", "name"):  # (nor is it a version of the pack to update)
                configmod.unset_value(path, "modpack", key)
            configmod.set_value(path, "updates", "strategy", '"mods-only"')  # stays on the beta
            for spec in configmod.load(root).mods:  # run with whichever mods support the beta
                configmod.set_mod_required(path, spec.source, spec.id, False)

        def run():
            proc = self.d.proc if self.d.proc and self.d.proc.running else None
            tmp = hub.staging_dir / f"beta-{time.time_ns()}"
            try:
                if proc:
                    proc.pause_saving()
                archive = transfer.export(self.m, tmp / "copy.zip", keep_secrets=True)  # (a copy on this computer)
            finally:
                if proc:
                    proc.resume_saving()
            try:
                sid, _ = hub.import_archive(archive, f"{name} (beta {version})", prepare)
            finally:
                rmtree(tmp, ignore_errors=True)
            copy = hub.get(sid)
            if copy is None or not copy.submit("install beta", copy.check_for_updates, True, version):
                raise RuntimeError("the copy was made but couldn't start installing; open it and press Update")
            return f"made a copy, \"{name} (beta {version})\", and is installing Minecraft {version} on it"
        return self._job("beta test copy", run)

    def rehearsal_status(self, q, b) -> dict:
        from . import rehearsal
        r = self.d.rehearsal
        return {"rehearsal": r.to_dict() if r else None, "report": rehearsal.load_report(self.m.config)}

    def start_rehearsal(self, q, b) -> dict:
        """Try the update on a copy of this server first (see rehearsal.py); the server isn't touched."""
        from . import rehearsal
        if not self.m.lock.installed:
            raise ApiError(400, "the server isn't installed yet")
        target = b.get("target") or None
        if target is not None and not (isinstance(target, str) and re.fullmatch(r"[A-Za-z0-9._+ -]{1,40}", target)):
            raise ApiError(400, "that isn't a Minecraft version")
        minutes = b.get("minutes", rehearsal.WATCH_DEFAULT)
        if not isinstance(minutes, int) or isinstance(minutes, bool) or not 1 <= minutes <= rehearsal.WATCH_MAX:
            raise ApiError(400, f"watch the copy for 1 to {rehearsal.WATCH_MAX} minutes")
        daemons = self.web.hub.daemons.values() if not self.web.hub.is_single else [self.d]
        if any(d.rehearsal is not None and d.rehearsal.state == "running" for d in daemons):
            raise ApiError(409, "an update test is already running; wait for it or stop it")
        if self.d.job:
            raise ApiError(409, f"busy: {self.d.job['name']} is running")
        r = self.d.start_rehearsal(target, minutes)
        return {"ok": True, "id": r.id}

    def stop_rehearsal(self, q, b) -> dict:
        r = self.d.rehearsal
        if r is None or r.state != "running":
            raise ApiError(404, "no update test is running")
        r.cancel.set()
        return {"ok": True}

    def remove_and_upgrade(self, q, b) -> dict:
        lag = (self.d.last_check or {}).get("lagging")
        version, mods = str(b.get("version", "")), b.get("mods")
        if not lag or lag["version"] != version:
            raise ApiError(409, "that's out of date; check for updates and try again")
        allowed = {x["config"] for x in lag["mods"] if x["config"]}
        if not isinstance(mods, list) or not mods or not set(map(str, mods)) <= allowed:
            raise ApiError(400, "pick mods from the list of mods holding the update back")
        return self._job("update", self.d.remove_and_upgrade, version, [str(x) for x in mods])

    def replace_world(self, q, b) -> dict:
        """Swap the server's world for another one (a backup is made first)."""
        from . import snapshots, world
        if self.d.state != "stopped":
            raise ApiError(409, "stop the server before replacing its world")
        choice = str(b.get("world", ""))
        if not re.fullmatch(r"(save:)?[a-f0-9]{16}", choice):
            raise ApiError(400, "pick a world first")
        source = self.web.hub.world_source(choice)
        dest = self.folder("world")  # (refused now, before anything is touched, if level-name isn't plain)

        def run():
            sd, cfg = self.m.server_dir, self.m.config
            if dest.exists():
                path = backup.create(sd, cfg.backups.dir, "before-new-world", cfg.backups.exclude)
                snapshots.record(path, self.m)
                log.info("backed up the old world to %s", path.name)
            info = world.replace(source, dest)
            if source.parent.parent == self.web.hub.staging_dir:
                rmtree(source.parent, ignore_errors=True)
            return f"the world is now {info.get('name') or dest.name}; press Start to play it"
        return self._job("replace world", run)

    # --------------------------------------------------------------- export
    @property
    def exports_dir(self) -> Path:
        hub = self.web.hub
        return (hub.exports_dir if not hub.is_single else self.m.config.root / "exports") / self.sid

    def exports(self, q, b) -> dict:
        from . import transfer
        d = self.exports_dir
        files = sorted(d.glob("*.craft-conductor.zip"), key=lambda p: p.stat().st_mtime, reverse=True) if d.is_dir() else []
        return {"folder": str(d), "exports": [{"name": p.name, "size": p.stat().st_size, "created": p.stat().st_mtime}
                                               for p in files],
                "parts": transfer.parts_present(self.m), "sensitive": sorted(transfer.sensitive_present(self.m)),
                "has_backups": bool(backup.list_backups(self.m.config.backups.dir))}

    def export_file(self, name: str) -> Path:
        path = self.exports_dir / name
        if Path(name).name != name or not name.endswith(".craft-conductor.zip") or not path.is_file():
            raise ApiError(404, "no such export")
        return path

    def export(self, q, b) -> dict:
        from . import parts, secretzip, transfer
        if (m := self.web.hub.moving()) and m.get("running") and m.get("kind") == "exports":
            raise ApiError(409, "Craft Conductor is moving the exports to another folder: export when it's done")
        include_backups = bool(b.get("backups"))
        holds = b.get("parts", list(parts.CHOICES))
        chosen = b.get("secrets", [])
        if not isinstance(holds, list) or not isinstance(chosen, list) or \
                any(x not in parts.CHOICES for x in holds) or any(x not in parts.SENSITIVE for x in chosen):
            raise ApiError(400, "pick what goes in the export from the list")
        # The password only ever goes back to whoever asked (never into the job's status).
        password = secretzip.new_password() if set(chosen) & transfer.sensitive_present(self.m) else None

        def run():
            proc = self.d.proc if self.d.proc and self.d.proc.running else None
            try:
                if proc:  # write everything to disk and hold it there while copying
                    proc.pause_saving()
                from .properties import read_properties
                name = server_name(read_properties(self.m.server_dir / "server.properties"), self.sid)
                path = transfer.export(self.m, self.exports_dir / transfer.export_name(name), include_backups,
                                       holds=holds, secrets=chosen, password=password)
            finally:
                if proc:
                    proc.resume_saving()
            return f"exported to {path.name}"
        started = self._job("export", run)
        return {**started, "password": password} if password else started

    def delete_export(self, q, b) -> dict:
        self.export_file(str(b.get("name", ""))).unlink()
        return {"ok": True}

    def restore_backup(self, q, b) -> dict:
        name = str(b.get("name", ""))
        path = self.m.config.backups.dir / name
        if Path(name).name != name or not path.is_file():
            raise ApiError(404, "no such backup")
        if self.d.state != "stopped":
            raise ApiError(409, "stop the server before restoring a backup")

        def run():
            from . import snapshots
            return snapshots.roll_back(path, self.m)
        return self._job("roll back", run)

    # ----------------------------------------------------------------- java
    def _old_java(self) -> tuple[Path | None, int]:
        """The Java folder servers had of their own before 0.23 (unused now, deleted by hand), and its size."""
        old = self.m.config.state_dir / "java"
        try:
            if not old.is_dir() or old.is_symlink() or old.resolve() == self.m.java.dir.resolve():
                return None, 0
            key = (str(old), old.stat().st_mtime_ns)
        except OSError:
            return None, 0
        cached = getattr(self, "_old_java_size", None)
        if not cached or cached[0] != key:
            from .java import folder_size
            size = folder_size(old)
            self._old_java_size = cached = (key, size)
        return old, cached[1]

    def _java_users(self, key: str, users: list[dict]) -> dict:
        """The servers' names, and their ids: an invited person sees only their own servers' names (access.server_answer)."""
        ids = {str(d.m.config.root): sid for sid, d in list(self.web.hub.daemons.items())}
        return {key: [u.get("name") or Path(u["root"]).name for u in users], f"{key}_ids": [ids.get(str(u["root"]), "") for u in users]}

    def java(self, q, b) -> dict:
        jm, lk = self.m.java, self.m.lock
        choice = None
        if lk.java_major:
            try:
                c = jm.choose(lk.java_major, offers=True)
                choice = {"source": c.source, "binary": c.binary, "major": c.major, "wanted": c.wanted,
                          "release": c.release, "note": c.note,
                          **self._java_users("also", jm.users_of(c) if c.binary else []),
                          "newer": [{"major": f.info.major, "path": f.path, "source": f.source} for f in c.newer]}
            except JavaError as e:
                choice = {"source": "missing", "note": str(e), "also": [], "newer": []}
        users = jm.store.users()
        shared = []
        for major, rels in jm.store.releases().items():
            used = [u for u in users if u.get("shared") and u.get("major") == major]
            shared.append({"major": major, **self._java_users("used_by", used), "releases": [
                {"release": j.release, "path": str(j.binary), "bytes": j.size, "running": bool(jm.store.running(j)),
                 "newest": i == 0} for i, j in enumerate(rels)]})
        old, old_bytes = self._old_java()
        return {
            "required": lk.java_major,
            "forced": self.m.config.java_version,
            "auto_install": self.m.config.java_auto_install,
            "choice": choice,
            "store": str(jm.dir),
            "shared": shared,
            "found": [{"path": f.path, "source": f.source, "major": f.info.major if f.info else None,
                       "arch": f.info.arch if f.info else None, "vendor": f.info.vendor if f.info else "",
                       "version": f.info.version if f.info else "", "problem": f.problem} for f in jm.found()],
            "configured": [{"major": k, "path": v} for k, v in sorted(self.m.config.java_versions.items())],
            "default": self.m.config.java_default,
            "old_folder": str(old) if old else None,
            "old_bytes": old_bytes,
        }

    def java_scan(self, q, b) -> dict:
        """Look for Java on this computer again (each new one is run with -version once)."""
        found = self.m.java.found(refresh=True)
        return {"ok": True, "count": sum(1 for f in found if f.info)}

    def java_install(self, q, b) -> dict:
        major = b.get("major")
        if isinstance(major, str) and re.fullmatch(r"[0-9]{1,2}", major):
            major = int(major)
        if type(major) is not int or not 8 <= major <= 99:
            raise ApiError(400, "invalid Java version")
        return self._job(f"install Java {major}", lambda: f"installed {self.m.java.install(major).release}")

    def java_update(self, q, b) -> dict:
        def run():
            failed: list[str] = []
            changed = self.m.java.update(failed)
            if not changed and failed:
                raise JavaError("\n".join(failed))
            if not changed:
                return "the shared Java is up to date"
            # (a line each: the page translates a message line by line, #542)
            return "\n".join(["the shared Java is updated; servers move to it at their next start:",
                              *(f"Java {major}: {new}" for major, _, new in changed), *failed])
        return self._job("update the shared Java", run)

    def java_remove(self, q, b) -> dict:
        major = b.get("major")
        if not isinstance(major, int) or isinstance(major, bool):
            raise ApiError(400, "invalid Java version")
        try:
            if not self.m.java.remove(major):
                raise ApiError(404, f"there's no shared Java {major}")
        except JavaError as e:
            raise ApiError(409, str(e)) from None
        return {"ok": True}

    def java_use(self, q, b) -> dict:
        """What the server runs on from its next start: "auto" (the version Minecraft needs), a newer
        version (asked for: some loaders and older mods break on one), a Java found on this computer
        (only one the scan found, never any path), or "shared" (drop its own Java for the shared one)."""
        cfg, required = self.m.config, self.m.lock.java_major
        value = str(b.get("version", "auto"))
        path = b.get("path")
        if value == "shared":
            if not required:
                raise ApiError(400, "nothing is installed yet")
            wanted = cfg.java_version or required
            configmod.unset_value(cfg.path, "java.versions", str(wanted))
            self.m.reload_config()
            return {"ok": True, "note": "applies the next time the server starts"}
        if value != "auto":
            if not value.isdigit():
                raise ApiError(400, 'use a major version such as 21, or "auto"')
            if required and int(value) < required:
                raise ApiError(400, f"Minecraft {self.m.lock.minecraft} needs Java {required}+")
        if path is not None:
            # (an invited person sees the home folder as "~" and the server's as "[server folder]": access.server_answer)
            roots = (cfg.root, self.m.server_dir)
            match = next((f for f in self.m.java.found() if path in (f.path, access.java_path(f.path, roots))), None)
            if match is None or match.info is None or match.problem:
                raise ApiError(400, "that Java isn't one Craft Conductor found on this computer: press Look again")
            major = match.info.major
            if value != ("auto" if major == required else str(major)):
                raise ApiError(400, f"that's Java {major}")
            configmod.set_value(cfg.path, "java.versions", str(major), json.dumps(match.path))
        configmod.set_value(cfg.path, "java", "version", json.dumps(value) if value == "auto" else value)
        self.m.reload_config()
        return {"ok": True, "note": "applies the next time the server starts"}

    # ------------------------------------------------------------- settings
    SETTINGS = {
        # key: (table, toml key, type)
        "memory": ("server", "memory", str),
        "aikar_flags": ("server", "aikar_flags", bool),
        "find_lag": ("server", "find_lag", bool),
        "player_ping": ("players", "ping", bool),   # (Craft Conductor's ping helper on the server: pinghelper.py)
        "cpu_cores": ("server", "cpu_cores", int),
        "priority": ("server", "priority", str),
        "restart_on_crash": ("server", "restart_on_crash", bool),
        "strategy": ("updates", "strategy", str),
        "mod_channel": ("updates", "mod_channel", str),
        "auto_upgrade": ("updates", "auto_upgrade", bool),
        "check_interval": ("updates", "check_interval", str),
        "warn_minutes": ("updates", "warn_minutes", list),
        "wait_for_empty": ("updates", "wait_for_empty", bool),
        "rehearse": ("updates", "rehearse", bool),
        "verify_boot": ("updates", "verify_boot", bool),
        "backups_keep": ("backups", "keep", int),
        "discord_webhook": ("notify", "discord_webhook", str),
        "schedule_restart": ("schedule", "restart", str),
        "schedule_backup": ("schedule", "backup", str),
        "restart_when_empty": ("schedule", "restart_when_empty", bool),
        "hours_on": ("schedule", "hours_on", bool),
        "hours": ("schedule", "hours", "names"),
        "hours_wait_for_players": ("schedule", "wait_for_players", bool),
        "hours_wait_minutes": ("schedule", "wait_minutes", int),
        "hours_backup_first": ("schedule", "backup_before_stop", bool),
        "backup_copy_to": ("backups", "copy_to", str),
        "backup_copy_keep": ("backups", "copy_keep", int),
        "backup_cloud": ("backups", "cloud", bool),
        "backup_cloud_keep": ("backups", "cloud_keep", int),
        "backup_include": ("backups", "include", "names"),
        "tunnel_address": ("tunnel", "address", str),
    }

    def settings(self, q, b) -> dict:
        c = self.m.config
        interval = c.updates.check_interval
        return {
            "memory": c.server.memory, "aikar_flags": c.server.aikar_flags, "find_lag": c.server.find_lag,
            "player_ping": c.player_ping,
            "cpu_cores": c.server.cpu_cores, "priority": c.server.priority, "cpu_count": limits.cpu_count(),
            "can_pin_cores": limits.can_pin_cores(),
            "restart_on_crash": c.restart_on_crash,
            "strategy": c.updates.strategy, "mod_channel": c.updates.mod_channel,
            "auto_upgrade": c.updates.auto_upgrade,
            "check_interval": f"{interval // 3600}h" if interval % 3600 == 0 else f"{interval // 60}m",
            "warn_minutes": c.updates.warn_minutes, "wait_for_empty": c.updates.wait_for_empty,
            "verify_boot": c.updates.verify_boot, "rehearse": c.updates.rehearse, "backups_keep": c.backups.keep,
            "discord_webhook": c.discord_webhook,
            **self._schedule_info(),
            "tunnel_address": c.tunnel_address,
            "port": number(read_properties(self.m.server_dir / "server.properties"), "server-port", 25565),
            **self._properties(),
            "properties_schema": serverprops.schema(),
            "choices": {"strategy": configmod.STRATEGIES, "mod_channel": configmod.CHANNELS},
        }

    def _game_settings(self, max_age: float = 30) -> dict[str, str]:
        """The settings that this Minecraft has as game rules, as the running game says ({}: it's off, or doesn't answer)."""
        from . import worldtools
        if not (self.d.proc and self.d.state == "running"):
            return {}
        return worldtools.read_settings(self.d.proc, self.m.lock.minecraft, max_age)

    def _properties(self) -> dict:
        """The advanced settings. The ones that this Minecraft has as game rules are what the game uses, and left out
        when that isn't known: what server.properties says of them does nothing there (#725)."""
        from . import worldtools
        props, rules = serverprops.current(read_properties(self.m.server_dir / "server.properties")), worldtools.setting_rules(self.m.lock.minecraft)
        return {"properties": {k: v for k, v in props.items() if k not in rules} | (self._game_settings() if rules else {}),
                "game_rules": list(rules), "game_runs": self.d.state == "running", "gone_settings": worldtools.gone_settings(self.m.lock.minecraft)}

    def _schedule_info(self) -> dict:
        import datetime as dt
        from . import schedule
        c = self.m.config
        out = {"schedule_restart": c.schedule.restart, "schedule_backup": c.schedule.backup,
               "restart_when_empty": c.schedule.restart_when_empty,
               "hours_on": c.schedule.hours_on, "hours": c.schedule.hours,
               "hours_wait_for_players": c.schedule.wait_for_players, "hours_wait_minutes": c.schedule.wait_minutes,
               "hours_backup_first": c.schedule.backup_before_stop, "hours_now": self.d.hours_info(),
               "backup_copy_to": str(c.backups.copy_to or ""), "backup_copy_keep": c.backups.copy_keep,
               "backup_include": c.backups.include,
               "backup_cloud": c.backups.cloud, "backup_cloud_keep": c.backups.cloud_keep,
               "backup_copy_ok": c.backups.copy_to is None or c.backups.copy_to.is_dir()}
        for name in ("restart", "backup"):
            expr = getattr(c.schedule, name)
            nxt = schedule.parse(expr).next_after(dt.datetime.now()) if expr else None
            out[f"schedule_{name}_words"] = schedule.describe(expr)
            out[f"schedule_{name}_next"] = nxt.timestamp() if nxt else None
        return out

    def _whitelist_off(self, knowingly: bool) -> bool:
        """Turning the whitelist off on a server that can be reached from the internet is allowed,
        but only once the person has seen the warning (the page asks every time, then sends
        ``whitelist_off_ok``). Said with 409 and the warning otherwise. True when it was asked."""
        from . import reach
        if not self.web.hub.why_reachable(self.d):
            return False
        if not knowingly:
            raise ApiError(409, reach.WHITELIST_OFF_WARNING, confirm="whitelist-off")
        return True

    def _whitelist_changed(self, on: bool, warned: bool = False) -> None:
        """Remember a whitelist turned off through the warning (it isn't turned on again by itself),
        and forget that once it's on again. Off while nothing could reach the server: the rule still
        turns it on when something does."""
        from . import reach
        state = reach.read_state(self.m.config.state_dir)
        if not state.get("guarded"):
            return
        if on and state.get("opted_out"):
            reach.write_state(self.m.config.state_dir, opted_out=False)
        elif not on and warned and not state.get("opted_out"):
            reach.write_state(self.m.config.state_dir, opted_out=True)

    def save_settings(self, q, b) -> dict:
        from . import worldtools
        b = dict(b)
        advanced = serverprops.validate(b.pop("properties", None))
        whitelist_off_ok = b.pop("whitelist_off_ok", None) is True
        # Those that are game rules in this version go to the game, not into the file (#725). One that access.body_needs took
        # for unchanged, but that somebody set just since, isn't set here: nobody looked whether this person may.
        seen, late = b.pop("__seen", None) or {}, []
        rules = {k: advanced.pop(k) for k in worldtools.setting_rules(self.m.lock.minecraft) if k in advanced}
        if rules:
            now = self._game_settings(max_age=60)
            rules = {k: v for k, v in rules.items() if now.get(k) != v}
            late = [k for k, v in rules.items() if now and seen.get(k) == v]
            if rules and not now:
                raise ApiError(409, "start the server first: PvP, monsters, the Nether and command blocks can only be changed while it runs")
        # (what's in the file of a setting that does nothing any more stays as it is, #740)
        for key in worldtools.gone_settings(self.m.lock.minecraft):
            advanced.pop(key, None)
        before = read_properties(self.m.server_dir / "server.properties").get("white-list", "false")
        warned = advanced.get("white-list") == "false" and before == "true" and self._whitelist_off(whitelist_off_ok)
        port = b.pop("port", None)
        if port is not None:
            try:
                port = int(port)
            except (TypeError, ValueError):
                raise ApiError(400, "the port must be a number") from None
            if not 1024 <= port <= 65535:
                raise ApiError(400, "the port must be between 1024 and 65535")
            clash = self.web.hub.ports(exclude=self.sid).get(port)
            if clash:
                raise ApiError(400, f"port {port} is already used by another server here ({clash})")
            if port in self.web.hub.reserved_ports():
                raise ApiError(400, f"Craft Conductor itself uses port {port} (the control panel or friends' downloads); pick another")
        props = self.m.server_dir / "server.properties"
        existing = read_properties(props)
        changed = {k: v for k, v in advanced.items() if existing.get(k, serverprops.BY_KEY[k].default) != v}
        if port is not None and str(port) != existing.get("server-port"):
            changed["server-port"] = str(port)
        if changed:  # (before anything is saved: all of it, or nothing)
            self._check_updating()
        path = self.m.config.path
        # All of them changed in memory and written once, whole, with no other change to the file between
        # (one at a time per setting, a save at the same moment could be lost, or a failure leave half).
        with configmod._edit_lock:
            original = text = configmod.read_text(path)
            for key, value in b.items():
                if key not in self.SETTINGS:
                    raise ApiError(400, f"unknown setting {key}")
                table, toml_key, kind = self.SETTINGS[key]
                if kind is bool:
                    literal = "true" if value is True else "false" if value is False else None
                elif kind is int:
                    try:
                        literal = str(int(value))
                    except (TypeError, ValueError):
                        raise ApiError(400, f"{key} must be a whole number") from None
                elif kind is list:
                    literal = json.dumps([int(x) for x in value])
                elif kind == "names":  # (a list of words: what backups hold)
                    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                        raise ApiError(400, f"{key} must be a list")
                    literal = json.dumps(value)
                else:
                    literal = json.dumps(str(value))
                if literal is None:
                    raise ApiError(400, f"{key} must be true or false")
                text = configmod.with_value(text, table, toml_key, literal)
            configmod.parse(self.m.config.root, tomllib.loads(text))  # validate
            configmod.write_text(path, text)
            try:
                self.m.reload_config()
            except Exception:
                configmod.write_text(path, original)
                raise
        if changed:
            self.m.server_dir.mkdir(parents=True, exist_ok=True)
            write_properties(props, changed)
            if "white-list" in changed:
                self._whitelist_changed(changed["white-list"] == "true", warned)
        self.web.hub.whitelist_when_reachable()  # (a playit.gg address saved: it can be reached now)
        missed = late + worldtools.change_settings(self.d.proc, self.m.lock.minecraft, {k: v for k, v in rules.items() if k not in late})
        log.info("settings saved")
        return {"ok": True, "not_set": missed}
