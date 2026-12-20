"""Player management: kick, ban/pardon, op/deop, whitelist.

While the server runs, actions are sent as console commands (the server then
updates its own JSON files). While it is stopped, craft-conductor edits ``ops.json``,
``banned-players.json``, ``banned-ips.json`` and ``whitelist.json`` directly,
which needs each player's UUID: from ``usercache.json``, Mojang's API, or, for
``online-mode=false`` servers, the offline UUID Minecraft derives from the name.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .http import HttpClient, HttpError
from .pinghelper import VANILLA_REASON   # (why there is no ping, when nothing says more: pinghelper.card gives the real reason)
from .properties import read_properties, write_properties

MOJANG_PROFILE = "https://api.mojang.com/users/profiles/minecraft"
# The same lookup at Mojang's other address: asked when the first is busy (it limits how often it's asked, #307).
MOJANG_PROFILE_2 = "https://api.minecraftservices.com/minecraft/profile/lookup/name"
MOJANG_BUSY = "Mojang is busy right now (it limits how often names are looked up): try again in a minute"
NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,16}$")
#: Bedrock players (through Geyser) on a server with Floodgate: their name is the prefix Floodgate puts
#: before it ("." unless its config.yml says otherwise) and their Xbox gamertag, spaces made _ (#212).
FLOODGATE_PREFIX = "."
FLOODGATE_CONFIGS = ("config/floodgate/config.yml", "plugins/floodgate/config.yml")
GAMERTAG_RE = re.compile(r"^[A-Za-z0-9_]{1,16}$")
#: Floodgate's own lookup of an Xbox gamertag (its UUIDs are made from the account's XUID)
GEYSER_XUID = "https://api.geysermc.org/v2/xbox/xuid"
#: A name on a join request or Discord's /whitelist, before it's checked against one server (Players.act):
#: a Java name, or a Bedrock one with Floodgate's usual "." in front.
REQUEST_NAME_RE = re.compile(r"^\.?[A-Za-z0-9_]{3,16}$")
FILES = {"ops": "ops.json", "bans": "banned-players.json", "ip_bans": "banned-ips.json",
         "whitelist": "whitelist.json", "usercache": "usercache.json"}

#: action -> (needs a running server, command template)
ACTIONS = {
    "kick": (True, "kick {name}{reason}"),
    "ban": (False, "ban {name}{reason}"),
    "pardon": (False, "pardon {name}"),
    "ban-ip": (False, "ban-ip {name}{reason}"),
    "pardon-ip": (False, "pardon-ip {name}"),
    "op": (False, "op {name}"),
    "deop": (False, "deop {name}"),
    "whitelist-add": (False, "whitelist add {name}"),
    "whitelist-remove": (False, "whitelist remove {name}"),
    "whitelist-on": (False, "whitelist on"),
    "whitelist-off": (False, "whitelist off"),
}
NO_TARGET = {"whitelist-on", "whitelist-off"}
IP_ACTIONS = {"ban-ip", "pardon-ip"}
#: Actions on a player whose answer the server's own words say more about than "sent" (a name that doesn't exist).
ANSWERED = {"kick", "ban", "pardon", "op", "deop", "whitelist-add", "whitelist-remove"}
_MISSING = re.compile(r"That player does not exist|No player was found|Unknown player", re.I)
_SAID = re.compile(r"Added .+ to the whitelist|Removed .+ from the whitelist|Player is already whitelisted|Player is not whitelisted|"
                   r"Made .+ a server operator|Made .+ no longer a server operator|De-opped|Banned |Unbanned |Kicked |Nothing changed",
                   re.I)


def _answer(lines: list[str], name: str) -> tuple[str, str] | None:
    """What the server said to a command about ``name``: ("missing", line) when there's no such player,
    ("said", the server's words) for an answer, None while it hasn't answered."""
    for line in lines:
        text = line.split("]: ", 1)[-1].strip()
        if _MISSING.search(text):
            return "missing", text
        if _SAID.search(text) and (name.lower() in text.lower() or re.search("whitelisted|Nothing changed", text, re.I)):
            return "said", text
    return None


#: one change to the server's player lists at a time while it's stopped: each reads the list, changes
#: it and writes it back, so two at once (two Allow clicks, the Discord whitelist sync) kept only one
_lists_lock = threading.Lock()


class PlayerError(Exception):
    pass


#: The most a broadcast may say (Minecraft's chat box takes 256 characters).
MAX_BROADCAST = 256

GOOD_PING, FAIR_PING = 100, 200   # milliseconds: under 100 is good, under 200 fair, above poor
#: Minecraft says 0 ms until it has measured a player: its first keep-alive goes 15 s after they join, and the
#: helper writes every 5 s. So in a player's first this-many seconds online a 0 is "not measured yet" (a dash);
#: after that it is a real 0 (someone on the server's own computer).
PING_SETTLING_SECONDS = 25


def ping_state(ms: int) -> str:
    """good / fair / poor, for the colour (and word) shown next to a player's ping."""
    return "good" if ms < GOOD_PING else "fair" if ms < FAIR_PING else "poor"


def broadcast_text(message: object) -> str:
    """What may be said to everyone: one line of at most MAX_BROADCAST characters. Line breaks and
    control characters are refused (not tidied), the console's own rule (process.check_command):
    the text goes into a ``say`` command, and a second line would be a second command."""
    from .process import check_command
    text = message.strip() if isinstance(message, str) else ""
    if not text:
        raise PlayerError("write a message to send")
    if len(text) > MAX_BROADCAST:
        raise PlayerError(f"that message is too long (at most {MAX_BROADCAST} characters)")
    try:
        check_command(text)
    except ValueError:
        raise PlayerError("a message is one line" if "\n" in text or "\r" in text
                          else "a message can't contain control characters") from None
    return text


def op_level(entry: dict) -> int | None:
    """An ops.json entry's permission level (1 to 4; 4 when the file doesn't say), or None when
    the file's value makes no sense: then the badge says OP and no more."""
    level = entry.get("level", 4)
    return level if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 4 else None


def offline_uuid(name: str) -> str:
    """The UUID an ``online-mode=false`` server gives a player (Java's nameUUIDFromBytes)."""
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode()).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30   # version 3
    digest[8] = (digest[8] & 0x3F) | 0x80   # IETF variant
    return str(uuid.UUID(bytes=bytes(digest)))


def floodgate_prefix(server_dir: Path) -> str | None:
    """The prefix Floodgate puts before Bedrock players' names on this server ("" when it was set to
    none), or None when the server has no Floodgate. Its config.yml is written at its first start;
    until then, the usual one."""
    for rel in FLOODGATE_CONFIGS:
        try:
            text = (server_dir / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"""^username-prefix:[ \t]*["']?([^"'\s#]{0,16})""", text, re.M)
        return m.group(1) if m else FLOODGATE_PREFIX
    for folder in ("mods", "plugins"):
        try:
            if any(f.name.lower().startswith("floodgate") and f.name.lower().endswith(".jar")
                   for f in (server_dir / folder).iterdir()):
                return FLOODGATE_PREFIX
        except OSError:
            pass
    return None


def floodgate_uuid(xuid: int) -> str:
    """The UUID Floodgate gives a Bedrock player: the Xbox account's XUID, in the low 64 bits."""
    return str(uuid.UUID(int=xuid))


def clean_reason(reason: str | None) -> str:
    # Commands are sent line by line, so a newline would start a second command.
    text = " ".join((reason or "").split())
    return text[:200]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S +0000")


def _named(entry: object, name: str) -> bool:
    """Whether a list entry is the player ``name`` (any case); hand-typed entries may be anything."""
    return isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"].lower() == name.lower()


def _is_ip(value: str) -> bool:
    """An IP address, and nothing else: it goes into a console command (ipaddress would also take
    an IPv6 "%scope" of any text, a new line included)."""
    if not re.fullmatch(r"[0-9A-Fa-f:.]{2,45}", value):
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


class Players:
    def __init__(self, server_dir: Path, http: HttpClient | None = None,
                 send: Callable[[str], None] | None = None, ask: Callable | None = None):
        self.server_dir = server_dir
        self.http = http or HttpClient()
        #: sends a console command; None when the server is not running
        self.send = send
        #: ``ask(command, parse, timeout)``: sends one and returns what the server answered (``parse`` gets
        #: the lines it printed); None when the server isn't running or can't say
        self.ask = ask
        self._prefix: str | None | bool = False  # (floodgate_prefix, read when first needed)

    # ------------------------------------------------------------ Bedrock
    @property
    def bedrock_prefix(self) -> str | None:
        if self._prefix is False:
            self._prefix = floodgate_prefix(self.server_dir)
        return self._prefix

    def gamertag(self, name: str) -> str | None:
        """The Xbox gamertag in a Bedrock player's name (Floodgate's prefix and the gamertag), or None
        when it isn't one: no Floodgate on this server, or a Java name."""
        prefix = self.bedrock_prefix
        if prefix and name.startswith(prefix) and GAMERTAG_RE.fullmatch(name[len(prefix):]):
            return name[len(prefix):]
        return None

    def valid_name(self, name: str) -> bool:
        return bool(NAME_RE.fullmatch(name)) or self.gamertag(name) is not None

    # ---------------------------------------------------------------- files
    def _read(self, key: str, strict: bool = False) -> list:
        """One of the server's JSON lists, as Minecraft writes them (UTF-8, whatever this computer's own
        text encoding). Missing: empty. One that's there but can't be read is empty too, for showing;
        with ``strict`` (it's about to be changed and written back) it's refused instead, so the
        change can't wipe every op, ban or name on it."""
        path = self.server_dir / FILES[key]
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return []
        except ValueError as e:  # (not JSON, or not UTF-8)
            if strict:
                raise PlayerError(f"{FILES[key]} in the server folder can't be read ({e}), so it wasn't changed: "
                                  "fix it or move it away, then try again") from None
            return []
        if isinstance(data, list):
            return data
        if strict:
            raise PlayerError(f"{FILES[key]} in the server folder isn't a list, so it wasn't changed: "
                              "fix it or move it away, then try again")
        return []

    def _write(self, key: str, entries: list) -> None:
        self.server_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.server_dir, prefix=".players-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(entries, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.server_dir / FILES[key])

    def _entries(self, key: str) -> list[dict]:
        """The list's well-formed entries (ones typed in by hand may not be), for showing."""
        return [e for e in self._read(key) if isinstance(e, dict)]

    @property
    def properties(self) -> dict[str, str]:
        return read_properties(self.server_dir / "server.properties")

    def summary(self, online: set[str] | None = None) -> dict:
        props = self.properties
        cache = sorted(self._entries("usercache"), key=lambda e: str(e.get("expiresOn", "")), reverse=True)
        return {
            "running": self.send is not None,
            "online": sorted(online or [], key=str.lower),
            "ops": [{"name": e.get("name"), "uuid": e.get("uuid"), "level": e.get("level", 4)}
                    for e in self._entries("ops")],
            "whitelist_enabled": props.get("white-list", "false") == "true",
            "whitelist": [{"name": e.get("name"), "uuid": e.get("uuid")} for e in self._entries("whitelist")],
            "bans": [{"name": e.get("name"), "uuid": e.get("uuid"), "reason": e.get("reason", ""),
                      "created": e.get("created", ""), "source": e.get("source", "")} for e in self._entries("bans")],
            "ip_bans": [{"ip": e.get("ip"), "reason": e.get("reason", ""), "created": e.get("created", "")}
                        for e in self._entries("ip_bans")],
            "known": [{"name": e.get("name"), "uuid": e.get("uuid")} for e in cache[:100]],
            "online_mode": props.get("online-mode", "true") != "false",
            "bedrock_prefix": self.bedrock_prefix or "",  # (Floodgate: Bedrock players' names start with it)
        }

    def roster(self, online: set[str] | list[str], pings: dict[str, int] | None = None,
               whitelist: bool = False, why_no_ping: str = VANILLA_REASON,
               joined: dict[str, float] | None = None, now: float | None = None) -> dict:
        """The Dashboard's Connected Players card: who is online, with only what is reliably known
        about each (operator, and at which level, from ops.json; ping when ``pings`` has a source),
        the player limit and whether the whitelist is on. Reads two small files and asks the
        server nothing, so the page can poll it. ``whitelist`` adds the listed names. ``joined``: when
        each player joined (Unix time), so a 0 ms that isn't a measurement yet shows as none."""
        props = self.properties
        ops = {e["name"].lower(): e for e in self._read("ops") if isinstance(e, dict) and isinstance(e.get("name"), str)}
        has_source = pings is not None     # ({} is a source that hasn't read anyone yet)
        pings = {k.lower(): v for k, v in (pings or {}).items()}
        joined, now = joined or {}, time.time() if now is None else now
        people = []
        for name in sorted(online, key=str.lower):
            entry = ops.get(name.lower())
            ms = pings.get(name.lower())
            ms = ms if isinstance(ms, int) and not isinstance(ms, bool) and ms >= 0 else None
            since = joined.get(name)
            if ms == 0 and since is not None and now - since < PING_SETTLING_SECONDS:
                ms = None                  # (not measured yet: Minecraft's 0 before its first keep-alive)
            people.append({"name": name, "op": entry is not None, "op_level": op_level(entry) if entry else None,
                           "ping_ms": ms, "ping_state": ping_state(ms) if ms is not None else None})
        try:
            limit = int(props.get("max-players", "20") or 20)
        except ValueError:
            limit = 20
        out = {"running": self.send is not None, "players": people, "max": limit,
               "whitelist_enabled": props.get("white-list", "false") == "true",
               "ping": {"available": has_source, "reason": "" if has_source else why_no_ping}}
        if whitelist:
            out["whitelist"] = sorted((e["name"] for e in self._read("whitelist")
                                       if isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"]), key=str.lower)
        return out

    # -------------------------------------------------------------- lookups
    def lookup(self, name: str) -> tuple[str, str]:
        """(uuid, correctly-cased name) for a player."""
        for entry in self._entries("usercache"):
            if _named(entry, name) and isinstance(entry.get("uuid"), str):
                return entry["uuid"], entry["name"]
        gamertag = self.gamertag(name)
        if gamertag is not None:
            return self._bedrock_lookup(gamertag)
        if self.properties.get("online-mode", "true") == "false":
            return offline_uuid(name), name
        profile = self._mojang(name)
        if profile is None:
            raise PlayerError(f"there is no Minecraft account named {name!r}" + self._bedrock_hint())
        return str(uuid.UUID(profile["id"])), profile.get("name", name)

    def _mojang(self, name: str) -> dict | None:
        """The account's profile from Mojang, or None when there's no account of that name. Mojang being
        busy (or out of reach) is never "no such account": the other lookup is asked, then PlayerError."""
        failure: HttpError | None = None
        for base in (MOJANG_PROFILE, MOJANG_PROFILE_2):
            try:
                profile = self.http.get_json(f"{base}/{name}")
            except HttpError as e:
                if e.status in (204, 404):
                    return None
                failure = e
                continue
            except ValueError:  # an empty 204 response
                return None
            return profile if isinstance(profile, dict) and isinstance(profile.get("id"), str) else None
        if failure is not None and failure.status == 429:
            raise PlayerError(f"couldn't look up {name!r}: {MOJANG_BUSY}") from failure
        raise PlayerError(f"couldn't look up {name!r} with Mojang: {failure.friendly if failure else 'no answer'}") from failure

    def _bedrock_lookup(self, gamertag: str) -> tuple[str, str]:
        """(Floodgate's uuid, its name for the player) for an Xbox gamertag, from Geyser's lookup."""
        name = f"{self.bedrock_prefix}{gamertag}"
        missing = f"there is no Xbox account with the gamertag {gamertag!r}"
        try:
            found = self.http.get_json(f"{GEYSER_XUID}/{gamertag}")
        except HttpError as e:
            if e.status in (400, 404):
                raise PlayerError(missing) from e
            raise PlayerError(f"couldn't look up the Xbox gamertag {gamertag!r}: {e}") from e
        except ValueError:
            raise PlayerError(f"couldn't look up the Xbox gamertag {gamertag!r}") from None
        try:
            xuid = int(found.get("xuid") if isinstance(found, dict) else None)
        except (TypeError, ValueError):
            raise PlayerError(missing) from None
        if not 0 < xuid < 1 << 64:
            raise PlayerError(missing)
        return floodgate_uuid(xuid), name

    def _bedrock_hint(self) -> str:
        prefix = self.bedrock_prefix
        return f" (for a Bedrock player, put {prefix} before their Xbox gamertag)" if prefix else ""

    # -------------------------------------------------------------- actions
    def act(self, action: str, name: str = "", reason: str | None = None) -> str:
        if action not in ACTIONS:
            raise PlayerError(f"unknown action {action!r}")
        needs_running, template = ACTIONS[action]
        name = name.strip()
        if action in IP_ACTIONS:
            # ban-ip also accepts the name of an online player.
            if not (_is_ip(name) or (action == "ban-ip" and self.valid_name(name))):
                raise PlayerError(f"{name!r} is not a valid IP address or player name")
            if action == "ban-ip" and not _is_ip(name) and self.send is None:
                raise PlayerError("banning a player's IP by name needs the server running; enter the IP instead")
            if action == "ban-ip" and _is_ip(name) and ipaddress.ip_address(name).is_loopback:
                # (players who come through a tunnel on this computer, playit.gg's, all have this address)
                raise PlayerError(f"{name} is this computer's own address: banning it would shut out everyone who joins "
                                  "through playit.gg, and you too. Ban the player's name instead")
        elif action not in NO_TARGET and not self.valid_name(name):
            raise PlayerError(f"{name!r} is not a valid player name" + self._bedrock_hint())
        if needs_running and self.send is None:
            raise PlayerError(f"{action} only works while the server is running")

        if self.send is not None:
            reason_text = clean_reason(reason)
            command = template.format(name=name, reason=f" {reason_text}" if reason_text else "")
            said_name = name
            gamertag = self.gamertag(name) if action in ("whitelist-add", "whitelist-remove") else None
            if gamertag is not None:
                # (Minecraft's own whitelist looks names up with Mojang; Floodgate's finds the Xbox account)
                command = f"fwhitelist {'add' if action == 'whitelist-add' else 'remove'} {gamertag}"
                said_name = gamertag
            if self.ask is not None and action in ANSWERED:
                said = self.ask(command, lambda lines: _answer(lines, said_name), 3)
                if said is not None:
                    kind, text = said
                    if kind == "missing":
                        if action == "kick":
                            raise PlayerError(f"{name} isn't online")
                        self._really_missing(name, gamertag)
                        raise PlayerError(f"there is no Minecraft account named {name!r}" + self._bedrock_hint())
                    return text
                return f"sent: {command}"
            self.send(command)
            return f"sent: {command}"
        return self._offline(action, name, clean_reason(reason))

    def _really_missing(self, name: str, gamertag: str | None) -> None:
        """The server said "That player does not exist", which it also says when Mojang was only busy
        answering its lookup (#307): asked again here, and a busy Mojang or an account that is there
        says so instead (raises PlayerError). Returns when there really is no such account."""
        if gamertag is not None or self.properties.get("online-mode", "true") == "false":
            return  # (Xbox accounts and offline servers: the server's word stands)
        if self._mojang(name) is not None:  # (raises when Mojang is busy for us too)
            raise PlayerError(f"the server couldn't find {name!r} because {MOJANG_BUSY[0].lower()}{MOJANG_BUSY[1:]}")

    def _offline(self, action: str, name: str, reason: str) -> str:
        if action in ("whitelist-on", "whitelist-off"):
            write_properties(self.server_dir / "server.properties",
                             {"white-list": "true" if action == "whitelist-on" else "false"})
            return "whitelist enabled" if action == "whitelist-on" else "whitelist disabled"  # (each a text: #549)

        if action in IP_ACTIONS:
            with _lists_lock:
                entries = [e for e in self._read("ip_bans", strict=True) if not (isinstance(e, dict) and e.get("ip") == name)]
                if action == "ban-ip":
                    entries.append({"ip": name, "created": _now(), "source": "craft-conductor", "expires": "forever",
                                    "reason": reason or "Banned by an operator."})
                self._write("ip_bans", entries)
            return f"banned IP {name}" if action == "ban-ip" else f"unbanned IP {name}"  # (each a text: #549)

        key = {"ban": "bans", "pardon": "bans", "op": "ops", "deop": "ops",
               "whitelist-add": "whitelist", "whitelist-remove": "whitelist"}[action]
        removing = action in ("pardon", "deop", "whitelist-remove")
        if removing:
            with _lists_lock:
                entries = self._read(key, strict=True)
                kept = [e for e in entries if not _named(e, name)]
                if len(kept) == len(entries):
                    raise PlayerError(f"{name} is not {'banned' if key == 'bans' else 'an operator' if key == 'ops' else 'whitelisted'}")
                self._write(key, kept)
            return {"pardon": f"unbanned {name}", "deop": f"{name} is no longer an operator",
                    "whitelist-remove": f"removed {name} from the whitelist"}[action]

        self._read(key, strict=True)  # (a list that can't be read isn't changed: said before asking Mojang)
        player_uuid, proper = self.lookup(name)  # (asks Mojang: done before the list is read to change it)
        with _lists_lock:
            entries = [e for e in self._read(key, strict=True) if not (isinstance(e, dict) and e.get("uuid") == player_uuid)]
            if action == "op":
                level = int(self.properties.get("op-permission-level", "4") or 4)
                entries.append({"uuid": player_uuid, "name": proper, "level": level, "bypassesPlayerLimit": False})
                message = f"made {proper} an operator (level {level})"
            elif action == "ban":
                entries.append({"uuid": player_uuid, "name": proper, "created": _now(), "source": "craft-conductor",
                                "expires": "forever", "reason": reason or "Banned by an operator."})
                message = f"banned {proper}"
            else:
                entries.append({"uuid": player_uuid, "name": proper})
                message = f"added {proper} to the whitelist"
            self._write(key, entries)
        return message + " (applies when the server starts)"
