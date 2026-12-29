"""The friend's side of an invite, as a page in their browser ("mcfui").

Double-clicking a server's download opens this page: it shows the server (name,
Minecraft version, mods), lets the friend tick the launchers to add it to (Minecraft
Launcher, Prism Launcher, Modrinth App, CurseForge), and shows progress. It only
listens on 127.0.0.1, behind a random secret in every URL, and stops when the page
is closed. The console flow (join.run_interactive) remains for when no browser opens.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Iterable
from urllib.parse import parse_qs, urlparse

from . import launchers, private
from .http import HttpError
from .mods.base import ModError
from .friendextras import ExtrasError
from .join import Invite, Joiner, JoinError, Unreachable, _supports_quick_play, validate_pack
from .opener import open_url
from .pagescript import own_script

log = logging.getLogger(__name__)

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' https: data:; style-src 'self'; "
                               f"script-src 'self' {own_script('join.html')}; "
                               "frame-ancestors 'none'; form-action 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
STATIC = {"": ("join.html", "text/html; charset=utf-8"), "join.js": ("join.js", "text/javascript; charset=utf-8"),
          "rich.js": ("rich.js", "text/javascript; charset=utf-8"),
          "pager.js": ("pager.js", "text/javascript; charset=utf-8"),
          "style.css": ("style.css", "text/css; charset=utf-8"), "icon.png": ("icon.png", "image/png"),
          "craft-conductor-theme.css": ("craft-conductor-theme.css", "text/css; charset=utf-8"),
          "craft-conductor-modern.css": ("craft-conductor-modern.css", "text/css; charset=utf-8"),
          "i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
          **{f"i18n/{code}.json": (f"i18n/{code}.json", "application/json; charset=utf-8")
             for code in ("es", "pt", "fr", "de", "hi", "zh", "vi", "ar", "ko")},
          # the pages' font and its license (as web.FONTS)
          **{f"fonts/{f.name}": (f"fonts/{f.name}", "font/woff2" if f.name.endswith(".woff2") else "text/plain; charset=utf-8")
             for f in resources.files("craft_conductor").joinpath("webui", "fonts").iterdir() if f.name.endswith((".woff2", "OFL.txt"))}}
ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
START_SERVER = -1  # run() result: the person chose to run their own server instead
IDLE_SECONDS = 180  # the page pings while it's open; stop a while after it's closed


class ExtrasChanges(Exception):
    """Some of the friend's extras don't fit the server's Minecraft: ask before going on."""

    def __init__(self, changes: list[dict], moved: bool):
        super().__init__("changes")
        self.changes = changes
        self.moved = moved  # the server runs another Minecraft than when this was set up last (else nothing was updated, #665)


def _invites_file(mc_dir: Path) -> Path:
    return mc_dir / "craft-conductor" / "invites.json"


def _running_file(mc_dir: Path) -> Path:
    """Where the open setup page is noted (its port and secret), so opening craft-conductor again, or an
    invite page's "Open in craft-conductor", brings that page back instead of starting a second copy."""
    return mc_dir / "craft-conductor" / "join-running.json"


CLOSE_WAIT_SECONDS = 10.0  # how long an older copy, asked to close, gets to stop answering


def _ask_running(port: int, token: str, rest: str, body: dict | None = None, timeout: float = 5) -> dict | None:
    """The open copy's answer (a POST when there's a body), or None when nothing answers there."""
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{port}/{token}/{rest}", method="GET" if body is None else "POST",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "X-CRAFT-CONDUCTOR": "1"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # this computer only, never a proxy
    try:
        with opener.open(req, timeout=timeout) as r:
            answer = json.loads(r.read() or b"{}")
            return answer if isinstance(answer, dict) else None
    except (OSError, ValueError):
        return None  # not running any more (a leftover note)


def _older_than_this(note: dict) -> bool:
    """Whether the open copy is an older Craft Conductor than this one. A copy from before 0.31.4 doesn't
    note its version at all: it's older. One that notes a version we can't read isn't taken as older."""
    from . import __version__
    from .selfupdate import newer
    if "version" not in note:
        return True
    return isinstance(note["version"], str) and newer(__version__, note["version"])


def _close_older(port: int, token: str) -> bool:
    """Ask an older copy that's open but not setting anything up to close, so this newer one takes over
    (#517). True once it has stopped answering. Not while it's setting Minecraft up: that would be cut
    off halfway, so it shows its page as before and this copy takes over the next time it's opened."""
    state = _ask_running(port, token, "api/progress")
    if state is None or state.get("running") is not False:
        return False
    if _ask_running(port, token, "api/quit", {}) is None:
        return False
    deadline = time.monotonic() + CLOSE_WAIT_SECONDS
    while time.monotonic() < deadline:
        if _ask_running(port, token, "api/progress", timeout=1) is None:
            return True
        time.sleep(0.2)
    return False


def hand_over(mc_dir: Path, invite: Invite | None) -> bool:
    """Ask a craft-conductor that's already setting up Minecraft to show its page again (with this invite,
    if one came along). True when it did, so this copy can simply exit. False when there's none, or when
    the open one was older and has closed, so this copy opens its own page instead (#517)."""
    try:
        data = json.loads(_running_file(mc_dir).read_text())
        port, token = int(data["port"]), str(data["token"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token) or not 0 < port < 65536:
        return False
    if _older_than_this(data) and _close_older(port, token):
        print(f"An older Craft Conductor ({data.get('version') or 'before 0.31.4'}) was still open: "
              "it's closed now, and this one takes over.", flush=True)
        return False
    answer = _ask_running(port, token, "api/reopen", {"invite": invite.code if invite else ""})
    return answer is not None and answer.get("ok") is True


def remembered(mc_dir: Path) -> list[dict]:
    """Servers this computer has joined: open craft-conductor again to update one, no invite needed."""
    try:
        data = json.loads(_invites_file(mc_dir).read_text())
        return [x for x in data if isinstance(x, dict) and isinstance(x.get("code"), str) and isinstance(x.get("name"), str)]
    except (OSError, ValueError, TypeError):
        return []


def _digest(pack: dict, manual: list[str], **more) -> str:
    import hashlib
    key = {"minecraft": pack.get("minecraft"), "loader": pack.get("loader"), "loader_version": pack.get("loader_version"),
           "mods": sorted(f"{m.get('filename')}|{m.get('sha1') or m.get('sha512')}" for m in pack.get("mods", [])),
           "manual": sorted(manual), **more}
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:20]


def pack_digest(pack: dict) -> str:
    """A short fingerprint of what setting this server up puts in a friend's game (Minecraft, loader, mods, the
    server's address, the modpack's own files), to tell later whether it changed since (changed_since())."""
    manual = [f"{m.get('filename') or m.get('name')}|{m.get('sha1')}" for m in pack.get("manual", [])]
    files = pack.get("pack_files") or {}
    last = "?" if files.get("kind") == "unknown" else (files.get("sha1") or "")[:12]  # (packfiles.UNKNOWN)
    return f"2:{_digest(pack, manual, address=pack.get('address'))}:{last}"


def changed_since(digest: object, pack: dict) -> bool:
    """Whether pressing Update would change the friend's game: ``digest`` is the pack_digest() it was set up with."""
    if not isinstance(digest, str) or not digest:
        return False
    if not digest.startswith("2:"):  # (from before 0.31.5, without the address and the files: compared as it was then,
        return digest != _digest(pack, [str(m.get("name")) for m in pack.get("manual", [])])  # or every server looks changed)
    return _differs(digest, pack_digest(pack))


def _differs(digest: str, now: str) -> bool:
    if now.endswith((":", "?")):  # (no modpack's files: the owner's side may just not have been able to look them up now)
        return digest.rpartition(":")[0] != now.rpartition(":")[0]
    return digest != now


def _launcher_digests(entry: dict) -> dict[str, str]:
    """What each launcher a server was set up in has of it: its pack_digest(). One for all, unless ``digests`` says
    otherwise: one of them failed, or was updated by itself ("": nothing there yet, #771)."""
    own, used = entry.get("digests"), entry.get("launchers")
    own = own if isinstance(own, dict) else {}
    return {k: str(own.get(k, entry.get("digest") or "")) for k in used if k in launchers.KEYS} if isinstance(used, list) else {}


def behind(entry: dict, pack: dict) -> list[str]:
    """The launchers of a remembered server that an Update would change."""
    return [k for k, d in _launcher_digests(entry).items() if changed_since(d, pack) or not d and entry.get("digests")]


def _host(code: str) -> str:
    """The computer an invite points at (to tell two servers of the same name apart)."""
    from .join import parse_invite
    try:
        return parse_invite(code).host
    except (JoinError, ValueError):
        return ""


def _same_server(x: dict, name: str, code: str, server_id: str | None) -> bool:
    """Whether a remembered entry is the server being remembered now. By the server's own id when both have
    one: two servers with the same name (both "A Minecraft Server") are two entries, #305. Without (an older
    Craft Conductor, or remembered before), by its name on the same computer."""
    if x["code"] == code:
        return True
    theirs = x.get("server_id")
    if isinstance(theirs, str) and server_id:
        return theirs == server_id
    return x["name"] == name and _host(x["code"]) == _host(code)


_invites_lock = threading.Lock()


def _write_invites(mc_dir: Path, items: list[dict]) -> None:
    path = _invites_file(mc_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    private.write_text(path, json.dumps(items[:20], indent=2))  # (the invites hold each server's secret)


def _note_heard(mc_dir: Path, heard: dict[str, dict]) -> None:
    """Keep what servers joined before just said: ``heard`` is invite code -> what changes in its entry (None: gone)."""
    with _invites_lock:
        items = remembered(mc_dir)
        now = [{k: v for k, v in {**x, **heard.get(x["code"], {})}.items() if v is not None} for x in items]
        if now != items:
            try:
                _write_invites(mc_dir, now)
            except OSError as e:  # (only for later: never in the way of setting up now)
                log.debug("couldn't keep what the servers said: %s", e)


# When nothing answers and the link's time has passed. Not said as a fact: the owner can give the same link more time,
# and their computer may just be off.
LINK_OVER = "can't reach the server, and your link has probably run out: ask the server's owner for a new one"


def _why_not(e: Exception, entry: dict) -> str:
    """Why a server's details didn't come. ``entry``: what's remembered about it (its link's end, as it last said)."""
    until = entry.get("link_until")
    if isinstance(e, Unreachable) and not e.answered and isinstance(until, int) and time.time() > until:
        return LINK_OVER
    return str(e)


def remember(mc_dir: Path, name: str, code: str, digest: str = "", server_id: str | None = None,
             launchers_used: list[str] | None = None, link_until: int | None = None, failed: Iterable[str] = (),
             memory_gb: int | None = None) -> None:
    """``failed``: the ones of ``launchers_used`` that this didn't work in: they have what they had, and are offered again.
    ``memory_gb``: the friend's own choice; None: the server's number, also when that changes (#772)."""
    entry = {"name": name[:100], "code": code, "at": time.time(), "digest": digest}
    if memory_gb:
        entry["memory_gb"] = memory_gb
    if link_until:
        entry["link_until"] = link_until
    if isinstance(server_id, str) and server_id:
        entry["server_id"] = server_id[:100]
    with _invites_lock:
        others, before, had = [], "", {}
        for x in remembered(mc_dir):
            if _same_server(x, name, code, server_id):
                before, had = before or str(x.get("digest") or ""), had or _launcher_digests(x)
            else:
                others.append(x)

        def now(before: str) -> str:
            if digest.endswith("?") and before.startswith("2:"):  # (the modpack's files stayed as they were: #618)
                return digest[:-1] + before.rpartition(":")[2]
            return digest
        entry["digest"] = now(before)
        if launchers_used:  # (the launchers it was set up with: an Update starts with those ticked, #476)
            has = {k: had.get(k, "" if had else before) for k in launchers_used if k in launchers.KEYS}
            has = {k: d if k in failed else now(d) for k, d in has.items()}
            # (and one that wasn't offered, as it had the newest already)
            has.update({k: d for k, d in had.items() if k not in has and d and not _differs(d, digest)})
            entry["launchers"] = list(has)
            if len(set(has.values())) > 1:
                entry["digests"] = has  # (an older version reads only ``digest``: it should say changed too)
                entry["digest"] = next((d for k, d in has.items() if k in failed and d), entry["digest"])
        _write_invites(mc_dir, [entry, *others])


def _known_site(url: str) -> bool:
    """Whether the page links a download by hand: the address is someone else's text (the server's, or its
    modpack's), so only CurseForge's site and the ones a modpack's files may come from (#590)."""
    from .modpack import pack_download
    return url.startswith("https://www.curseforge.com/") or pack_download(url)


def clean_label(text: str) -> str:
    """A name the friend typed for a server: one line, at most 60 characters ("" when there's none)."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())[:60]


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Connections waiting to be accepted: the page fires off about eight at once. Windows refuses the ones past this
    # number, and a page whose script was refused stays at "Loading the server's details…" (#639; Python has 5).
    request_queue_size = 64


class JoinUI:
    def __init__(self, invite: Invite | None, pack: dict | None = None, mc_dir: Path | None = None,
                 prism_dir: Path | None = None, out_dir: Path | None = None, http=None):
        self.invite = invite
        self.pack = validate_pack(pack) if pack else None
        self.pack_error = ""
        self.memory: int | None = None  # (GB, chosen in this window; 0: the server's number)
        self.prism_dir = prism_dir
        self.out_dir = out_dir
        self.lines: list[str] = []
        self._mc_dir, self._http = mc_dir, http
        self.joiner = self._joiner_for(invite)
        self.wants_server = False  # "I want to run my own server instead" (no invite)
        self.token = secrets.token_urlsafe(18)
        self.results: list[dict] = []
        self.running = False
        self.run_id = 0  # (counts the setups since this page opened: the Progress box shows only the current one, #475)
        self.done = threading.Event()
        self.last_seen = time.monotonic()
        self._lock = threading.Lock()
        self.httpd: _Server | None = None
        self.url = ""
        self.open_browser = open_url
        self.note = None  # (called with the results, for a single-player game: not when it was an invite's server)

    # ------------------------------------------------------------ state
    def _say(self, line: str) -> None:
        with self._lock:
            self.lines.append(line)
        print(line, flush=True)

    def load_pack(self, again: bool = False) -> None:
        """The server's details. ``again``: also when they're here already: its mods or its name may have changed since
        the page was opened, and a setup from the old ones said that it's ready (#855). A server that doesn't answer just
        then changes nothing; one that says no to the invite does."""
        with self._lock:
            invite, joiner, before = self.invite, self.joiner, self.pack
            if invite is None or before is not None and (self.running or not again):
                return
        try:
            pack = joiner.fetch_pack()
        except JoinError as e:
            why = _why_not(e, next((x for x in remembered(joiner.mc) if x["code"] == invite.code), {}))
            with self._lock:
                if self.invite is invite and self.pack is before and not self.running and (before is None or not isinstance(e, Unreachable)):
                    self.pack, self.pack_error = None, why
            return
        with self._lock:
            if self.invite is not invite or self.pack is not before or self.running:  # (another server's page by now)
                return
            self.pack_error = ""
            if pack != before:
                self.pack = pack
        _note_heard(joiner.mc, {invite.code: {"link_until": pack["link_until"]}})

    def use_invite(self, text: str) -> None:
        """An invite pasted on the page (craft-conductor was opened without one)."""
        from .join import parse_invite
        invite = parse_invite(text)
        with self._lock:
            if self.running:  # (picked in another tab: what's being set up stays the page's server, #795)
                raise RuntimeError("already setting things up")
            self.invite, self.pack, self.pack_error, self.memory = invite, None, "", None
            self.joiner = self._joiner_for(invite)
        self.load_pack()
        if self.pack is None:
            raise ValueError(self.pack_error or "couldn't reach the server")

    def check_remembered(self, start: int = 0, count: int | None = None) -> list[dict]:
        """Whether each server joined before has changed (Minecraft, mods, address...) since: asked of each
        server, a few at once, briefly, over its pinned HTTPS. ``told``: ``error`` is a reason for the friend to read.
        ``start``, ``count``: only these of the list (the page asks for some at a time, so slow ones don't hold up all, #778)."""
        from concurrent.futures import ThreadPoolExecutor
        from .http import HttpClient
        from .join import parse_invite

        heard: dict[str, dict] = {}

        def one(entry: dict) -> dict:
            out = {"code": entry["code"], "changed": None, "minecraft": None, "error": None, "told": False}
            try:
                http = self._http or HttpClient(retries=1, timeout=8, cache_ttl=0)
                pack = Joiner(parse_invite(entry["code"]), mc_dir=self._mc_dir, http=http, say=lambda _: None).fetch_pack()
                out["minecraft"] = pack.get("minecraft")
                out["changed"] = bool(behind(entry, pack)) if entry.get("digests") else changed_since(entry.get("digest"), pack)
                heard[entry["code"]] = {"link_until": pack["link_until"]}
                now = pack_digest(pack)
                if entry.get("digest") and not entry["digest"].startswith("2:") and not out["changed"] and not now.endswith("?"):
                    heard[entry["code"]].update(digest=now, digests=None)  # (so the next new address is noticed)
            except (JoinError, HttpError, OSError, ValueError) as e:
                out["error"] = _why_not(e, entry)
                out["told"] = out["error"] == LINK_OVER or isinstance(e, JoinError) and not isinstance(e, Unreachable)
            return out
        items = remembered(self.joiner.mc)[start:None if count is None else start + count]
        if not items:
            return []
        with ThreadPoolExecutor(max_workers=4) as pool:
            answers = list(pool.map(one, items))
        _note_heard(self.joiner.mc, heard)
        return answers

    def ask_to_join(self, name: str) -> str:
        if self.invite is None:
            raise ValueError("there's no invite to ask with")
        return self.joiner.ask_to_join(name)

    def info(self, again: bool = False) -> dict:
        self.load_pack(again)
        p = self.pack
        need = self.invite is None and p is None
        copied = None
        if need:  # an invite the friend copied: filled in for them
            from . import clipboard
            found = clipboard.invite()
            copied = found.code if found else None
        return {
            "need_invite": need,
            "running": self.running, "finished": bool(self.results),
            "copied_invite": copied,
            "remembered": [{**x, "host": _host(x["code"])} for x in remembered(self.joiner.mc)] if need else [],
            # (when done: a way back to Servers you've joined from the page itself, #354)
            "joined_before": self.joined_before(),
            "pack": None if p is None else {
                "name": p["name"], "address": p["address"], "minecraft": p["minecraft"], "loader": p["loader"],
                "loader_version": p.get("loader_version"), "mods": [m["name"] for m in p.get("mods", [])],
                "manual": [{**m, "url": m["url"] if _known_site(m["url"]) else ""} for m in p.get("manual", [])], "icon": p.get("icon") if str(p.get("icon") or "").startswith("data:image/png;base64,") else None,
                "quick_play": _supports_quick_play(p["minecraft"]), "memory_gb": int(p.get("memory_gb") or 4),
                "whitelist": bool(p.get("whitelist")) and self.invite is not None},
            "error": self.pack_error,
            "name_here": self.name_here() if p is not None else None,
            "setup_launchers": self.setup_launchers() if p is not None else [],
            "own_memory_gb": self.own_memory() if p is not None else None,
            "system_gb": _system_gb(),
            "launchers": [f.to_dict() for f in launchers.detect(self.joiner.mc, self.prism_dir)],
        }

    # ------------------------------------------------------ the friend's extras
    def store(self):
        from .friendextras import Store
        if self.pack is None:
            raise ValueError(self.pack_error or "the server's details haven't loaded")
        from .join import server_slug  # (a server sending its own id: its extras apart from another of the same name, #254)
        return Store(self.joiner.mc, self.pack["name"], server_slug(self.joiner.mc, self.pack) if self.pack.get("server_id") else None)

    def extras(self) -> dict:
        from .friendextras import MOD_LOADERS, SHADER_LOADERS
        data = self.store().load()
        loader = self.pack["loader"]
        return {"items": data["items"], "deps": data.get("deps", []), "minecraft": self.pack["minecraft"],
                "kinds": {"shader": loader in SHADER_LOADERS, "resourcepack": True, "mod": loader in MOD_LOADERS}}

    def _resolve(self, data: dict):
        from .friendextras import resolve
        included = {m.get("project") for m in self.pack.get("mods", []) if m.get("project")}
        return resolve(self.joiner.http, data, self.pack, included)

    def check_extras(self) -> dict:
        """Which extras fit the server's Minecraft, what comes along with them, and what doesn't fit."""
        from .friendextras import changes_for
        store = self.store()
        data = store.load()
        entries, problems = self._resolve(data)
        adds = [{"name": e["name"], "needed_by": e.get("needed_by")} for e in entries if e.get("needed_by")]
        if data.get("deps") != adds:  # remembered, so the list can show what each extra brings along
            store.change(lambda d: d.update(deps=adds))
        return {"adds": adds,
                "changes": changes_for(data, self.pack, problems), "previous": data.get("minecraft"),
                "minecraft": self.pack["minecraft"]}

    def _mine(self, items: list[dict]) -> dict | None:
        """What's remembered here about this server."""
        sid, code = self.pack.get("server_id"), self.invite.code if self.invite else ""
        return next((x for x in items if _same_server(x, self.pack["name"], code, sid if isinstance(sid, str) else None)), None)

    def own_memory(self) -> int | None:
        """The memory the friend chose for this server, in GB; None when they left it at the server's number (#772)."""
        if self.memory is not None:
            return self.memory or None
        gb = (self._mine(remembered(self.joiner.mc)) or {}).get("memory_gb")
        return gb if type(gb) is int and 1 <= gb <= 64 else None

    def setup_launchers(self) -> list[str]:
        """The launchers this server was set up with here before (empty: not known, so the usual default). When only some
        of them don't have the newest, those (#771)."""
        mine = self._mine(remembered(self.joiner.mc))
        return behind(mine, self.pack) or list(_launcher_digests(mine)) if mine else []

    def name_here(self) -> dict:
        """The name this server goes by on this computer: in the launchers, the multiplayer list and
        Servers you've joined. Its own name, unless another server here has it already: then the friend
        names this one (#306, #355), and a server named before keeps that name when it's updated."""
        if self.pack is None:
            return {"label": "", "taken": False, "suggested": ""}
        name, items = self.pack["name"], remembered(self.joiner.mc)
        mine = self._mine(items)
        if mine is not None:
            return {"label": mine["name"], "taken": False, "suggested": mine["name"]}
        others = {x["name"].casefold() for x in items}
        if name.casefold() not in others:
            return {"label": name, "taken": False, "suggested": name}
        n = 2
        while f"{name} ({n})".casefold() in others:
            n += 1
        return {"label": "", "taken": True, "suggested": clean_label(f"{name} ({n})")}

    def setup(self, targets: list[str], memory_gb: int | None = None, accept_changes: bool = False,
              name: str = "") -> None:
        targets = [t for t in targets if t in launchers.KEYS]
        if not targets:
            raise ValueError("pick at least one launcher")
        self.load_pack(again=True)
        pack = self.pack  # (this server, whatever page is opened while the extras are looked up)
        if pack is None:
            raise ValueError(self.pack_error or "the server's details haven't loaded")
        here = self.name_here()
        label = clean_label(name) or here["label"] or here["suggested"]  # (never a second server of the same name)
        if memory_gb is not None:  # the friend's own choice for their computer
            if not 1 <= int(memory_gb) <= 64:
                raise ValueError("pick between 1 and 64 GB of memory")
            if int(memory_gb) != self.own_memory():  # (the server's number chosen again: it's followed again)
                self.memory = 0 if int(memory_gb) == int(self.pack.get("memory_gb") or 4) else int(memory_gb)
        own = self.own_memory()
        # Their own extras: some may not fit the server's (new) Minecraft. Ask before changing anything.
        from .friendextras import apply_changes, changes_for
        store = self.store()
        data = store.load()
        notes: list[str] = []
        if data["items"]:
            entries, problems = self._resolve(data)
            if problems and not accept_changes:
                raise ExtrasChanges(changes_for(data, pack, problems), data.get("minecraft") not in (None, pack["minecraft"]))
            store.keep_files(data)
            if problems:
                data, notes = apply_changes(store, pack, problems)
                entries, _ = self._resolve(data)
            store.change(lambda d: d.update(minecraft=pack["minecraft"]))  # (and keeps one added meanwhile)
            install_pack = {**pack, "mods": pack.get("mods", []) + entries}
        else:
            install_pack = pack
        install_pack = {**install_pack, "name": label, **({"memory_gb": own} if own else {})}
        with self._lock:
            if self.running:
                raise RuntimeError("already setting things up")
            if self.pack is not pack:  # (another server's page by now: #793)
                raise ValueError("Nothing was changed.")
            self.running = True
            self.results = []
            self.lines = []     # (only this setup's lines: not the last server's, #475)
            self.run_id += 1
            invite, joiner = self.invite, self.joiner  # (this server's, to the end)

        def work():
            try:
                self._say(f"Setting up Minecraft {pack['minecraft']} for {label}")
                for note in notes:
                    self._say(note)
                self.results = joiner.run_targets(install_pack, targets, prism_dir=self.prism_dir, out_dir=self.out_dir)
                if invite and invite.fp and any(r.get("ok") for r in self.results):
                    # (install_pack: without the modpack's file when it couldn't be had, so it's something new later, #618)
                    done = {**pack, "pack_files": install_pack.get("pack_files")}
                    remember(joiner.mc, label, invite.code, pack_digest(done),
                             pack.get("server_id"), targets, pack.get("link_until"),  # to update it next time
                             [r["launcher"] for r in self.results if not r.get("ok")], own)
                elif self.note and invite is None:
                    self.note(self.results)
            except HttpError as e:
                log.warning("setting up failed: %s", e)
                self._say(f"A download failed: {e}.")
            except Exception as e:  # keep the page informed whatever happens
                log.exception("setting up failed")
                self._say(f"Something went wrong: {e}")
            finally:
                self.running = False
                self._say("Finished.")
        threading.Thread(target=work, daemon=True).start()

    def open_again(self, key: str) -> bool:
        from . import opener
        r = next((x for x in self.results if x.get("launcher") == key and x.get("ok")), None)
        if r is None:
            return False
        if key == "minecraft":
            return self.joiner.open_launcher()
        if key == "prism":
            return launchers.open_prism(launchers_slug(self.pack, self.joiner.mc), self.pack["address"])
        if key == "modrinth":
            return opener.open_path(Path(r["where"]))
        return opener.reveal(Path(r["where"]))

    # ------------------------------------------------------------ serving
    def start(self) -> str:
        ui = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status: int, body: bytes, ctype: str) -> None:
                self.send_response(status)
                for k, v in HEADERS.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _json(self, status: int, data) -> None:
                self._send(status, json.dumps(data).encode(), "application/json")

            def _route(self) -> str | None:
                host = (self.headers.get("Host") or "").lower()
                port = ui.httpd.server_address[1]
                if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                    self._json(403, {"error": "forbidden"})
                    return None
                path = urlparse(self.path).path
                prefix = f"/{ui.token}/"
                if not path.startswith(prefix):
                    self._json(404, {"error": "not found"})
                    return None
                ui.last_seen = time.monotonic()
                return path[len(prefix):]

            def do_GET(self):
                rest = self._route()
                if rest is None:
                    return
                if rest in STATIC:
                    name, ctype = STATIC[rest]
                    self._send(200, resources.files("craft_conductor").joinpath("webui", name).read_bytes(), ctype)
                elif rest == "api/info":
                    self._json(200, ui.info(again=True))
                elif rest.startswith("api/extras"):
                    try:
                        if rest == "api/extras":
                            self._json(200, ui.extras())
                        elif rest == "api/extras/check":
                            self._json(200, ui.check_extras())
                        elif rest == "api/extras/search":
                            from .friendextras import search
                            q = parse_qs(urlparse(self.path).query)
                            if ui.pack is None:
                                raise ValueError(ui.pack_error or "the server's details haven't loaded")
                            self._json(200, search(ui.joiner.http, (q.get("kind") or [""])[0],
                                                   (q.get("q") or [""])[0], ui.pack,
                                                   int((q.get("offset") or ["0"])[0] or 0),
                                                   (q.get("sort") or [""])[0], (q.get("category") or [""])[0]))
                        elif rest == "api/extras/project":  # the details pane
                            from .browse import Browser
                            pid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
                            if not ID_RE.fullmatch(pid):
                                raise ValueError("bad project id")
                            self._json(200, Browser(ui.joiner.http).project("modrinth", pid))
                        elif rest == "api/extras/requires":  # what a mod brings along, before adding it
                            from .friendextras import MOD_LOADERS
                            from .mods.modrinth import ModrinthProvider
                            from .web import mod_requirements
                            pid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
                            if not ID_RE.fullmatch(pid):
                                raise ValueError("bad project id")
                            if ui.pack is None or ui.pack["loader"] not in MOD_LOADERS:
                                raise ValueError("this server can't run mods")
                            self._json(200, mod_requirements(ModrinthProvider(ui.joiner.http), pid,
                                                             MOD_LOADERS[ui.pack["loader"]], ui.pack["minecraft"]))
                        elif rest == "api/extras/categories":
                            from .browse import Browser
                            from .friendextras import KINDS
                            kind = (parse_qs(urlparse(self.path).query).get("kind") or [""])[0]
                            if kind not in KINDS:
                                raise ValueError("unknown kind")
                            self._json(200, {"categories": Browser(ui.joiner.http).categories("modrinth", KINDS[kind][1])})
                        else:
                            self._json(404, {"error": "not found"})
                    except (ValueError, ExtrasError, ModError) as e:
                        self._json(400, {"error": str(e)})
                    except HttpError as e:
                        self._json(502, {"error": e.friendly})
                elif rest == "api/remembered/check":
                    start = (parse_qs(urlparse(self.path).query).get("from") or ["0"])[0]
                    self._json(200, {"servers": ui.check_remembered(int(start) if re.fullmatch("[0-9]{1,3}", start) else 0, 10)})
                elif rest == "api/progress":
                    query = parse_qs(urlparse(self.path).query)
                    try:
                        since = max(0, int((query.get("since") or ["0"])[0] or 0))
                        seen_run = int((query.get("run") or ["-1"])[0] or -1)
                    except ValueError:
                        self._json(400, {"error": "bad request"})
                        return
                    with ui._lock:
                        run = ui.run_id
                        lines = ui.lines[since if seen_run == run else 0:]  # (another setup since: all of this one's)
                        n = len(ui.lines)
                    self._json(200, {"lines": lines, "next": n, "run": run, "running": ui.running, "results": ui.results,
                                          "joined_before": ui.joined_before()})
                else:
                    self._json(404, {"error": "not found"})

            def do_POST(self):
                # The body first, even for a request that's then refused: Windows resets a connection
                # closed with data unread, and the page would get "connection reset" instead.
                try:
                    length = max(0, min(int(self.headers.get("Content-Length") or 0), 64 * 1024))
                except ValueError:
                    length = 0
                raw = self.rfile.read(length) if length else b""
                rest = self._route()
                if rest is None:
                    return
                if self.headers.get("X-CRAFT-CONDUCTOR") != "1":
                    self._json(403, {"error": "missing header"})
                    return
                try:
                    body = json.loads(raw or b"{}")
                    if rest == "api/invite":
                        ui.use_invite(str(body.get("invite", ""))[:2000])
                        self._json(200, ui.info())
                    elif rest == "api/reopen":  # craft-conductor was opened again: show this page again
                        ui.reopen(str(body.get("invite", ""))[:2000])
                        self._json(200, {"ok": True})
                    elif rest == "api/back":  # ← Servers you've joined, once a server is set up
                        ui.back_to_list()
                        self._json(200, ui.info())
                    elif rest == "api/ask-to-join":
                        result = ui.ask_to_join(str(body.get("name", "")).strip()[:16])
                        self._json(200, {"ok": result != "slow down", "result": result})
                    elif rest == "api/own-server":  # not joining after all: open craft-conductor's control panel
                        ui.wants_server = True
                        ui.done.set()
                        self._json(200, {"ok": True})
                    elif rest == "api/setup":
                        mem = body.get("memory_gb")
                        launchers = body.get("launchers")
                        ui.setup([str(x) for x in launchers] if isinstance(launchers, list) else [],
                                 int(mem) if isinstance(mem, (int, float)) else None, body.get("accept_changes") is True,
                                 str(body.get("name") or "")[:200])
                        self._json(200, {"ok": True})
                    elif rest == "api/extras/add":
                        ui.store().add(str(body.get("kind", "")), str(body.get("id", "")), str(body.get("slug", "")),
                                       str(body.get("name", "")))
                        check = ui.check_extras()  # first: it remembers what comes along
                        self._json(200, {**ui.extras(), **check})
                    elif rest == "api/extras/remove":
                        ui.store().remove(str(body.get("id", "")))
                        try:
                            ui.check_extras()  # what's still brought along
                        except HttpError:
                            pass  # offline: the list catches up next time
                        self._json(200, ui.extras())
                    elif rest == "api/extras/enable":
                        ui.store().set_enabled(str(body.get("id", "")), body.get("enabled") is True, (ui.pack or {}).get("minecraft"))
                        self._json(200, ui.extras())
                    elif rest == "api/open":
                        self._json(200, {"ok": ui.open_again(str(body.get("launcher", "")))})
                    elif rest == "api/quit":
                        ui.done.set()  # before replying, so whoever asked sees it done
                        self._json(200, {"ok": True})
                    else:
                        self._json(404, {"error": "not found"})
                except ExtrasChanges as e:
                    self._json(409, {"error": "some of your extras don't fit this Minecraft version", "changes": e.changes,
                                     "moved": e.moved})
                except (ValueError, RuntimeError, ExtrasError, JoinError) as e:
                    self._json(400, {"error": str(e)})
                except HttpError as e:
                    self._json(502, {"error": e.friendly})

        self.httpd = _Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/{self.token}/"
        self._note_running()
        return self.url

    def _note_running(self) -> None:
        from . import __version__
        path = _running_file(self.joiner.mc)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # (it holds the page's secret; the version lets a newer copy opened later take over, #517)
            private.write_text(path, json.dumps({"port": self.httpd.server_address[1], "token": self.token,
                                                 "pid": os.getpid(), "version": __version__}))
        except OSError as e:
            log.debug("couldn't note the open page: %s", e)

    def _joiner_for(self, invite: Invite | None) -> Joiner:
        """What sets Minecraft up: for the invite, or a placeholder until one comes (no invite yet)."""
        return Joiner(invite or Invite("localhost", 1, "local-" + "0" * 16), mc_dir=self._mc_dir, http=self._http,
                      say=self._say)

    def joined_before(self) -> bool:
        """Done, and there's a Servers you've joined to go back to (#354)."""
        return bool(self.results) and not self.running and bool(remembered(self.joiner.mc))

    def back_to_list(self) -> bool:
        """Back to the page with no invite (Servers you've joined), unless Minecraft is being set up now."""
        with self._lock:
            if self.running:
                return False
            self.invite, self.pack, self.pack_error, self.memory, self.results = None, None, "", None, []
            self.lines = []
            self.joiner = self._joiner_for(None)
            self.wants_server = False
        return True

    def reopen(self, invite_text: str) -> None:
        """Show the page again (someone closed the tab, then opened craft-conductor again). The invite
        (a new one, or the same one again) replaces the current one unless Minecraft is being set up
        right now, and its mods are asked for again: the server's owner may have changed them, or
        paused the links while fixing them (#210). Opened again without an invite, it goes back to
        Servers you've joined, not the server shown last (#354)."""
        if not invite_text:
            self.back_to_list()
        elif not self.running:
            from .join import parse_invite
            try:
                new = parse_invite(invite_text)
                with self._lock:
                    if not self.running:  # (nor when it began just now)
                        self.invite, self.pack, self.pack_error, self.memory, self.results = new, None, "", None, []
                        self.lines = []
                        self.joiner = self._joiner_for(new)
            except JoinError as e:
                log.debug("ignored an invite handed over: %s", e)
        self.open_page()

    def show(self, pack: dict) -> bool:
        """Play on this computer, pressed again on the same server (#596): this page once more, with ``pack``, the server
        as it is now (or how far it is, when it's being set up). False when the page isn't this server's any more: it has
        closed, or an invite was opened in it since (reopen())."""
        pack = validate_pack(pack)
        with self._lock:
            if self.done.is_set() or self.invite is not None or self.pack is None:
                return False
            if not self.running:
                self.pack, self.pack_error, self.results, self.lines = pack, "", [], []
            self.last_seen = time.monotonic()
        self.open_page()
        return True

    def open_page(self) -> None:
        self.last_seen = time.monotonic()
        threading.Thread(target=self.open_browser, args=(self.url,), daemon=True).start()

    def stop(self) -> None:
        self.done.set()  # (closed after a while of no page, too: nothing answers here any more, #596)
        if self.httpd:
            try:
                path = _running_file(self.joiner.mc)
                if json.loads(path.read_text()).get("token") == self.token:
                    path.unlink()
            except (OSError, ValueError, AttributeError):
                pass
            self.httpd.shutdown()
            self.httpd.server_close()

    def wait(self) -> None:
        while not self.done.wait(2):
            with self._lock:
                if not self.running and time.monotonic() - self.last_seen > IDLE_SECONDS:
                    self.done.set()


def _system_gb() -> int | None:
    from .setup import total_ram_gb
    total = total_ram_gb()
    return int(total) if total else None


def launchers_slug(pack: dict, mc: Path) -> str:
    from .join import server_slug
    return server_slug(mc, pack)


def run(invite: Invite | None, pack: dict | None = None, mc_dir: Path | None = None,
        open_browser=open_url) -> int | None:
    """Show the page; ``None`` when no browser could be opened (use the console instead)."""
    ui = JoinUI(invite, pack=pack, mc_dir=mc_dir)
    if pack is None and hand_over(ui.joiner.mc, invite):
        print("Craft Conductor is already setting up Minecraft: its page is open in your browser again.")
        return 0
    ui.open_browser = open_browser
    url = ui.start()
    try:
        if not open_browser(url):
            return None
        print("Craft Conductor opened a page in your browser to set up Minecraft for this server.")
        print(f"If it didn't appear, open {url}")
        print("Keep this window open until you're done there.", flush=True)
        ui.wait()
        if ui.wants_server:
            return START_SERVER
        return 0 if any(r.get("ok") for r in ui.results) else 1
    finally:
        ui.stop()
