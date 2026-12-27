"""`craft-conductor join`: set up a friend's Minecraft to play on a craft-conductor server.

The friend downloads craft-conductor from the server's invite page. The file is named after the
server and carries the invite (host, share port and secret) in its name, so
double-clicking it is enough. It then:

1. fetches the server's client pack (clientpack.py) from the share server;
2. installs the matching Minecraft version and mod loader into the official
   Minecraft Launcher (which keeps handling sign-in: craft-conductor never sees a password);
3. downloads the mods into a folder of their own (other installations are untouched),
   checking every file's hash and only accepting Modrinth/CurseForge downloads;
4. adds an installation named after the server, and puts the server in its
   multiplayer list (on Minecraft 1.20+ it joins straight away);
5. opens the Minecraft Launcher.

Prism Launcher, the Modrinth App and CurseForge are set up by launchers.py; the page
where the friend picks launchers is joinui.py.

Running it again brings the mods in line with the server (e.g. after it upgraded).
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Callable
from urllib.parse import quote, urlparse

from . import nbt, private, removal
from .desktop import child_env, outside_bundle
from .clientpack import FORMAT, allowed_url, short_name
from .config import LINK_DAYS
from .http import HashMismatch, HttpClient, HttpError, sha1_file, site_error
from .loaders.fabric import FABRIC_META, QUILT_META
from .loaders.forge import FORGE_MAVEN, NEOFORGE_MAVEN

log = logging.getLogger(__name__)

PROFILE_FILES = ("launcher_profiles.json", "launcher_profiles_microsoft_store.json")
INVITE_IN_NAME = re.compile(r"\(craft-conductor-([A-Za-z0-9_-]{8,200})\)")
LOADERS = ("vanilla", "fabric", "quilt", "neoforge", "forge")
MANIFEST = ".craft-conductor-client.json"
FOLDERS = ("mods", "resourcepacks", "shaderpacks")  # where a pack's files go in the game directory
_JAR = re.compile(r"(?!\.)[^/\\:*?\"<>|]{1,200}\.jar")  # a mod's file name, from a server: never a path


def _path(noted: str) -> str:
    """Where a file named in the manifest's ``mods`` is, in the game folder."""
    return noted if "/" in noted else f"mods/{noted}"


def _manifest(game_dir: Path) -> tuple[dict, set[str], set[str]]:
    """What was noted about a friend's game folder: all of it, the files put there, and the ones downloaded by hand."""
    try:
        state = json.loads((game_dir / MANIFEST).read_text())
        state = state if isinstance(state, dict) else {}
        return (state, {x for x in state.get("mods") or [] if isinstance(x, str)},
                {x for x in state.get("by_hand") or [] if isinstance(x, str)})
    except (OSError, ValueError):
        return {}, set(), set()


def folder_of(m: dict) -> str:
    return m.get("folder") if m.get("folder") in FOLDERS else "mods"


LINK_SECONDS = max(LINK_DAYS) * 86400  # the longest a link can work


class JoinError(Exception):
    pass


class InUse(JoinError):
    """The game (or its launcher) has the files open that an update is about: nothing was changed (#770)."""

    def __init__(self):
        super().__init__("its files are in use: close Minecraft (and your launcher, if that doesn't help), then update again")


def _download_failed(e: BaseException) -> bool:
    """What an update did stays then: the next try goes on from there. Anything else is put back (#770)."""
    return isinstance(e.__cause__ if isinstance(e, JoinError) else e, (HttpError, HashMismatch))


class Unreachable(JoinError):
    """The server's details couldn't be got. ``answered``: something did answer there, with an error."""

    def __init__(self, message: str, answered: bool = False):
        super().__init__(message)
        self.answered = answered


@dataclass(frozen=True)
class Invite:
    """Where a server's friend download is, its secret, and the fingerprint of the certificate
    it must present: connections are HTTPS, and pinned to that certificate (tlscert.py)."""
    host: str
    port: int
    token: str
    fp: str = ""

    @property
    def netloc(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{host}:{self.port}".lower()

    @property
    def url(self) -> str:
        return f"https://{self.netloc}/join/{self.token}"

    @property
    def code(self) -> str:
        """What friends paste into craft-conductor (it's also in the invite link after the #)."""
        raw = f"{self.host}|{self.port}|{self.token}|{self.fp}".encode()
        return "craft-conductor-" + base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @property
    def link(self) -> str:
        """The server's own address with the fingerprint (for `craft-conductor join`; not for browsers)."""
        return f"{self.url}#{self.fp}"

    def page_link(self, name: str = "") -> str:
        """The link friends click: craft-conductor's invite page on GitHub Pages (a real certificate, so no
        browser warning). The invite follows the #, which browsers never send anywhere: the
        page reads it, offers craft-conductor's download from GitHub, and hands the invite to craft-conductor."""
        tail = "/" + quote(name.strip()[:60], safe="") if name.strip() else ""
        return f"{INVITE_PAGE}#{self.code}{tail}"


INVITE_PAGE = "https://silverwrx03.github.io/craft-conductor/join/"
CODE = re.compile(r"craft-conductor-[A-Za-z0-9_-]{40,400}")
OLD_INVITE = ("that invite is from an older Craft Conductor and isn't secure; ask the server's owner "
              "for a new one (their Craft Conductor needs updating first)")


def _checked(host: str, port, token: str, fp: str) -> Invite:
    try:
        port = int(port)
    except (TypeError, ValueError):
        raise JoinError("that invite has a bad port") from None
    if not re.fullmatch(r"[A-Za-z0-9.:-]{1,253}", host or "") or not 1 <= port <= 65535 \
            or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token or ""):
        raise JoinError("that doesn't look like a Craft Conductor invite")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", fp or ""):
        raise JoinError(OLD_INVITE)
    return Invite(host, port, token, fp)


def parse_invite(text: str) -> Invite:
    """An invite code (craft-conductor-...) or link (https://host:port/join/<secret>#<fingerprint>)."""
    text = text.strip().strip('"').strip("'").strip("<>")
    code = CODE.search(text)
    if code and not text.startswith("craft-conductor-"):  # an invite page link, a craft-conductor:// link, a whole message
        return parse_invite(code.group(0))
    if "://" in text:
        try:
            u = urlparse(text)
            port = u.port  # (raises for one that isn't a port, like ":99999")
        except ValueError:  # (and for a broken [address])
            raise JoinError("that link isn't a Craft Conductor invite: its address or port is damaged") from None
        m = re.fullmatch(r"/join/([A-Za-z0-9_-]+)(/.*)?", u.path)
        if u.scheme not in ("http", "https") or not m or not u.hostname:
            raise JoinError("that link isn't a Craft Conductor invite (it should look like https://.../join/...)")
        if u.scheme != "https":
            raise JoinError(OLD_INVITE)
        return _checked(u.hostname, port or 443, m.group(1), u.fragment)
    code = text.removeprefix("craft-conductor-")
    try:
        raw = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)).decode()
        parts = raw.split("|")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise JoinError("that doesn't look like a Craft Conductor invite") from None
    if len(parts) == 3:
        raise JoinError(OLD_INVITE)
    if len(parts) != 4:
        raise JoinError("that doesn't look like a Craft Conductor invite")
    return _checked(*parts)


def invite_from_name(path: str | Path) -> Invite | None:
    """The invite carried in a downloaded file's name, e.g. "Join My Server (craft-conductor-XXXX).exe"."""
    m = INVITE_IN_NAME.search(Path(path).name)
    if not m:
        return None
    try:
        return parse_invite(m.group(1))
    except JoinError:
        return None


def minecraft_dir(env=None, home: Path | None = None) -> Path:
    """The Minecraft Launcher's folder. ``env`` and ``home``: another account's environment and home
    folder (the uninstall reads the person's, never its own process's); this process's by default."""
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    if os.name == "nt":
        return Path(env.get("APPDATA") or home / "AppData" / "Roaming") / ".minecraft"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "minecraft"
    return home / ".minecraft"


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "server"


SERVERS_FILE = "servers.json"  # in <.minecraft>/craft-conductor: each server's id -> the name its things go by
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")
_servers_lock = threading.Lock()


def server_slug(mc: Path, pack: dict) -> str:
    """The name everything for this server goes by on this computer: its game folder
    (``craft-conductor/<name>``), launcher profile and version, Prism instance, and the friend's extras.

    It was the server's name alone, so two servers named alike (two people who kept "A Minecraft Server")
    shared all of them, each setup undoing the other's (#254). A server sending its own id (``server_id``)
    keeps the name it got the first time; the first one keeps the plain name (so a setup made before
    stays where it is), another one of the same name gets ``<name>-<its id>``. A server from an older
    Craft Conductor (no id) goes by its name, as before."""
    base = slugify(pack["name"])
    sid = pack.get("server_id")
    if not isinstance(sid, str):
        return base
    path = mc / "craft-conductor" / SERVERS_FILE
    with _servers_lock:
        try:
            known = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = {}
        known = {k: v for k, v in known.items() if isinstance(v, str) and _SLUG.fullmatch(v)} if isinstance(known, dict) else {}
        if sid in known:
            return known[sid]
        taken = set(known.values())
        slug, n = (base if base not in taken else f"{base}-{sid[:6]}"), 2
        while slug in taken:
            slug, n = f"{base}-{sid[:6]}-{n}", n + 1
        known[sid] = slug
        _write_json(path, known)
    return slug


LOADERS_FILE = "loaders.json"  # in <.minecraft>/craft-conductor: the loader versions Craft Conductor put in the launcher
_VERSION_ID = re.compile(r"[A-Za-z0-9._+-]{1,100}")


def loaders_installed(mc: Path) -> list[str]:
    """The mod loader versions (``versions/<id>``) Craft Conductor added to the launcher itself: the
    uninstall takes them away with its games when nothing else uses them (#401). One that was there
    before isn't in it."""
    try:
        data = json.loads((mc / "craft-conductor" / LOADERS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found = data.get("versions") if isinstance(data, dict) else None
    return [v for v in dict.fromkeys(found) if isinstance(v, str) and _VERSION_ID.fullmatch(v)] if isinstance(found, list) else []


def _record_loader(mc: Path, vid: str) -> None:
    with _servers_lock:
        known = loaders_installed(mc)
        if vid not in known:
            _write_json(mc / "craft-conductor" / LOADERS_FILE, {"versions": [*known, vid]})


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _supports_quick_play(minecraft: str) -> bool:
    """Minecraft 1.20+ can join a server straight from the launcher (--quickPlayMultiplayer)."""
    nums = [int(n) for n in re.findall(r"\d+", minecraft.split("-")[0])[:2]]
    if not nums:
        return False
    major, minor = nums[0], (nums[1] if len(nums) > 1 else 0)
    return major > 1 or minor >= 20


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    private.replace(tmp, path)


def validate_pack(pack: object, base: str | None = None) -> dict:
    """Check a pack before using it. ``base`` is the invite link it came from: the server's
    own files for players are downloaded from there (and only from there). Anything
    unexpected is refused before it's acted on."""
    if not isinstance(pack, dict) or pack.get("format") != FORMAT:
        raise JoinError("the server sent something this version of Craft Conductor doesn't understand; "
                        "download the invite again")
    name, mc, loader = pack.get("name"), pack.get("minecraft"), pack.get("loader")
    if not isinstance(name, str) or not name.strip():
        raise JoinError("the server's name is missing")
    # One line: the name goes into launchers' settings files (Prism's is one setting per line). And a long one is
    # shortened here too: a server on an older version sends all of it (#777).
    pack["name"] = short_name(" ".join(re.sub(r"[\x00-\x1f\x7f]", " ", name).split()))
    if not pack["name"]:
        raise JoinError("the server's name is missing")
    if not isinstance(mc, str) or not re.fullmatch(r"\d+(\.\d+){1,3}(-[A-Za-z0-9.]+)?", mc):
        raise JoinError("the server's Minecraft version is missing")
    if loader not in LOADERS:
        raise JoinError(f"this server uses {loader!r}, which Craft Conductor can't set up for players")
    lv = pack.get("loader_version")
    if loader != "vanilla" and not (isinstance(lv, str) and re.fullmatch(r"[A-Za-z0-9.+_-]{1,64}", lv)):
        raise JoinError("the server's mod loader version is missing")
    if pack.get("singleplayer") is True and pack.get("address") == "":
        pass  # a single-player game (singleplayer.py): no server to join
    elif not isinstance(pack.get("address"), str) or not re.fullmatch(r"[A-Za-z0-9.:\[\]-]{1,260}", pack["address"]):
        raise JoinError("the server's address is missing")
    for key in ("mods", "manual"):  # (lists, from whichever server sent them)
        if not isinstance(pack.get(key, []), list):
            raise JoinError("the server sent something this version of Craft Conductor doesn't understand; "
                            "download the invite again")
    # Mods to download by hand: shown as links on the friend's page, so https ones only.
    pack["manual"] = [m for m in pack.get("manual", []) if isinstance(m, dict) and isinstance(m.get("url"), str)
                      and m["url"].startswith("https://") and isinstance(m.get("name"), str)]
    own = f"{base}/mods/" if base else None
    if not own:  # no invite (a server folder on this computer): its own files can't be fetched
        pack["mods"] = [m for m in pack.get("mods", []) if not (isinstance(m, dict) and m.get("local"))]
    for m in pack.get("mods", []):
        if not isinstance(m, dict) or not _JAR.fullmatch(str(m.get("filename", ""))):
            raise JoinError("the server's mod list has a bad file name in it")
        if m.get("local") and own and str(m.get("url", "")).startswith(own) and m.get("sha1"):
            continue  # one of the server owner's own files, from the server itself
        if not allowed_url(str(m.get("url", ""))):
            raise JoinError(f"{m.get('name')}: Craft Conductor only downloads mods from Modrinth or CurseForge")
        if not (m.get("sha512") or m.get("sha1")):
            raise JoinError(f"{m.get('name')}: the mod list has no checksum for it")
    if not (isinstance(pack.get("server_id"), str) and re.fullmatch(r"[0-9a-f]{16}", pack["server_id"])):
        pack.pop("server_id", None)  # (its own id, #254: none from an older Craft Conductor; an odd one isn't used)
    from . import packfiles
    try:  # (the modpack's configs and scripts: from CurseForge or Modrinth only, checked, #288)
        pack["pack_files"] = packfiles.checked(pack.get("pack_files"))
    except ValueError as e:
        raise JoinError(f"the server's modpack: {e}") from None
    return pack


class Joiner:
    def __init__(self, invite: Invite, mc_dir: Path | None = None, http: HttpClient | None = None,
                 say: Callable[[str], None] = print, run=subprocess.run, java_probe=None):
        self.invite = invite
        self.mc = mc_dir or minecraft_dir()
        self.http = http or HttpClient(cache_ttl=0)
        if invite.fp:  # the server's own address: HTTPS, and only with the certificate the invite names
            self.http.pin(invite.netloc, invite.fp)
        self.say = say
        self.run_cmd = run
        self.java_probe = java_probe
        self.old_files: list[str] = []  # (what sync_mods found the friend has to delete themselves)
        self.settings: dict[Path, bytes | None] = {}

    # ------------------------------------------------------------ steps
    def fetch_pack(self) -> dict:
        try:
            pack = self.http.get_json(f"{self.invite.url}/pack.json")
        except HttpError as e:
            if e.status == 404:
                raise JoinError("the server doesn't recognise this invite any more; ask for a new one") from e
            if e.status == 410:
                raise JoinError("this invite has expired; ask the server's owner for a new link") from e
            if e.status == 423:
                raise JoinError("the server's owner is fixing its mods so that Minecraft starts with them. "
                                "Try again later (the same invite works)") from e
            raise Unreachable(f"couldn't reach the server at {self.invite.host}:{self.invite.port} ({e}). "
                              "Is Craft Conductor running there, and is the share port forwarded?",
                              answered=e.status is not None) from e
        pack = validate_pack(pack, self.invite.url)
        # When the link runs out, by this computer's clock (the server says how long it still works): by then its
        # download port may be closed, and nothing there can say why (#599). None: not said (an older version), or odd.
        left = pack.get("link_seconds")
        return {**pack, "link_until": int(time.time()) + left if type(left) is int and 0 < left <= LINK_SECONDS else None}

    def ask_to_join(self, name: str) -> str:
        """Ask the server's owner to let this Minecraft name in (for a server with a whitelist)."""
        if not re.fullmatch(r"[A-Za-z0-9_]{3,16}", name):
            raise JoinError("that isn't a Minecraft name (3 to 16 letters, numbers or _)")
        try:
            result = str(self.http.post_json(f"{self.invite.url}/request", {"name": name}).get("result", "asked"))
        except HttpError as e:
            if e.status == 429:
                return "slow down"
            if e.status == 410:
                raise JoinError("this invite has expired; ask the server's owner for a new link") from e
            raise JoinError(f"couldn't reach the server to ask ({e.friendly})") from e
        return result

    def profiles(self) -> list[Path]:
        found = [self.mc / f for f in PROFILE_FILES if (self.mc / f).exists()]
        if not found:
            raise JoinError(f"couldn't find the Minecraft Launcher's files in {self.mc}. Install the Minecraft "
                            "Launcher from minecraft.net, open it and sign in once, then run this again.")
        return found

    def install_loader(self, pack: dict) -> str:
        """Put the loader's version into the launcher; returns its version id."""
        mc, loader, lv = pack["minecraft"], pack["loader"], pack.get("loader_version")
        if loader == "vanilla":
            return mc  # the launcher downloads Minecraft itself
        if loader in ("fabric", "quilt"):
            meta = FABRIC_META if loader == "fabric" else QUILT_META
            profile = self.http.get_json(f"{meta}/versions/loader/{mc}/{lv}/profile/json")
            vid = str(profile.get("id", ""))
            if not _VERSION_ID.fullmatch(vid):
                raise JoinError(f"{loader} sent an unexpected version")
            fresh = not (self.mc / "versions" / vid).exists()
            _write_json(self.mc / "versions" / vid / f"{vid}.json", profile)
            if fresh:
                _record_loader(self.mc, vid)
            return vid
        vid = f"neoforge-{lv}" if loader == "neoforge" else f"{mc}-forge-{lv}"
        if (self.mc / "versions" / vid / f"{vid}.json").exists():
            return vid
        url = (f"{NEOFORGE_MAVEN}/{lv}/neoforge-{lv}-installer.jar" if loader == "neoforge"
               else f"{FORGE_MAVEN}/{mc}-{lv}/forge-{mc}-{lv}-installer.jar")
        self.say(f"  installing {loader.capitalize()} {lv} (this takes a minute or two)")
        java = self.java(int(pack.get("java_major") or 21))
        with tempfile.TemporaryDirectory() as tmp:
            jar = Path(tmp) / "installer.jar"
            self.http.download(url, jar)
            from .desktop import NO_WINDOW
            proc = self.run_cmd([java, "-jar", str(jar), "--installClient", str(self.mc)], cwd=tmp, **NO_WINDOW,
                                capture_output=True, text=True, errors="replace", env=child_env())
            if proc.returncode != 0:
                tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-15:])
                raise JoinError(f"the {loader} installer failed:\n{tail}")
        if not (self.mc / "versions" / vid / f"{vid}.json").exists():
            raise JoinError(f"the {loader} installer didn't create {vid}")
        _record_loader(self.mc, vid)
        return vid

    def java(self, major: int) -> str:
        from .java import JavaManager, probe
        cfg = SimpleNamespace(java_image="jre", java_default="java", java_versions={}, java_version=None,
                              java_auto_install=True)
        # (a Java of its own for the loader's installer, in the friend's Minecraft folder)
        return JavaManager(cfg, self.http, self.java_probe or probe, scan=False,
                           store=self.mc / "craft-conductor" / ".craft-conductor" / "java").select(major)

    def write_version(self, pack: dict, base: str, slug: str) -> str:
        """Our own launcher version: the loader's, plus joining the server on start (1.20+).
        No "jar": with one the launcher plays versions/<minecraft>/<minecraft>.jar without downloading it,
        so the game closed at once for anyone who hadn't played that Minecraft before. Without it the
        launcher fetches the game into this version's folder, as for the loaders' own versions."""
        vid = f"craft-conductor-{slug}"
        data = {"id": vid, "inheritsFrom": base, "type": "release", "time": _now(), "releaseTime": _now()}
        if pack["address"] and _supports_quick_play(pack["minecraft"]):
            data["arguments"] = {"game": ["--quickPlayMultiplayer", pack["address"]]}
        _write_json(self.mc / "versions" / vid / f"{vid}.json", data)
        return vid

    def sync_mods(self, pack: dict, game_dir: Path) -> tuple[int, int]:
        """Download what's missing or changed; remove files craft-conductor put here that are no longer wanted
        (the server dropped a mod, or the friend removed one of their extras). Each file is noted as soon as it's
        here, so an update cut off half-way leaves nothing the next one doesn't know about (#598). ``pack`` names no
        modpack's file afterwards when it couldn't be had: what's noted about the update is what's there (#618). When a
        file can't be changed, everything is put back (#770)."""
        from . import packfiles
        self.check_free(pack, game_dir)
        game_dir.mkdir(parents=True, exist_ok=True)
        undo = packfiles.Undo(game_dir)
        try:
            done = self._sync_mods(pack, game_dir, undo.keep)
        except BaseException as e:
            if not _download_failed(e):
                undo.back()
            raise
        finally:
            undo.done()
        self.settings = {}
        return done

    def check_free(self, pack: dict, game_dir: Path) -> None:
        """Raises InUse when a program has a file open that sync_mods would replace or take away."""
        from . import packfiles
        state, placed, _ = _manifest(game_dir)
        wanted = {f"{folder_of(m)}/{m['filename']}": m.get("sha1") for m in pack.get("mods", [])}
        for rel in {_path(x) for x in placed} | wanted.keys() | packfiles.changing(pack.get("pack_files"), state):
            path = packfiles._inside(game_dir, rel)
            if path is None or removal.held([path]) is None:
                continue
            try:
                same = wanted.get(rel) and sha1_file(path) == wanted[rel]
            except OSError:
                same = False
            if not same and removal.held([path], 2.0):  # (an antivirus looks at a file for a moment)
                raise InUse()

    def _sync_mods(self, pack: dict, game_dir: Path, keep: Callable) -> tuple[int, int]:
        from . import packfiles
        mods_dir = game_dir / "mods"
        mods_dir.mkdir(exist_ok=True)
        manifest_path = game_dir / MANIFEST
        keep(manifest_path)
        state, placed, by_hand = _manifest(game_dir)
        noted = [m["filename"] if folder_of(m) == "mods" else f"{folder_of(m)}/{m['filename']}" for m in pack.get("mods", [])]
        wanted, fetched, gone_packs = set(noted), 0, []
        # One that only got other capitals is the same file on most computers: it gets its new name, and stays (#776).
        for old, new in packfiles.other_names(game_dir, map(_path, placed), map(_path, wanted)).items():
            keep(game_dir / old)
            packfiles.rename_to(game_dir, new)
            placed = placed - {old, old.removeprefix("mods/")} | {new.removeprefix("mods/")}
            if new.startswith("resourcepacks/"):
                gone_packs.append(old.rpartition("/")[2])  # (its old name goes from the game's settings)
        for m, here in zip(pack.get("mods", []), noted):
            dest = game_dir / folder_of(m) / m["filename"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and m.get("sha1") and sha1_file(dest) == m["sha1"]:
                continue
            self.say(f"  downloading {m['name']}")
            keep(dest)
            try:
                self.http.download(m["url"], dest, sha1=m.get("sha1"), sha512=m.get("sha512"))
            except (HttpError, HashMismatch) as e:
                if m.get("unfit"):
                    if not dest.is_file():  # (else: what's there stays)
                        self.leave_out(pack, m)
                        if noted.count(here) == 1:  # (else: another one has that name)
                            wanted.discard(here)
                    continue
                if isinstance(e, HttpError):
                    raise
                raise JoinError(f"{m['name']} didn't match its checksum, so it wasn't installed") from e
            fetched += 1
            if here not in placed:
                placed.add(here)
                state["mods"] = sorted(placed)
                _write_json(manifest_path, state)
        removed = 0
        for old in placed - wanted:
            folder, _, name = old.rpartition("/")
            if folder == "resourcepacks":
                gone_packs.append(name)
            if (folder or "mods") in FOLDERS and name and "\\" not in name and (game_dir / (folder or "mods") / name).is_file():
                keep(game_dir / (folder or "mods") / name, True)
                (game_dir / (folder or "mods") / name).unlink(missing_ok=True)
                removed += 1
        # A mod to download by hand is the friend's own file: one the server doesn't use any more is named, not deleted.
        asked = {n for n in (str(m.get("filename") or "") for m in pack.get("manual", [])) if _JAR.fullmatch(n)}
        same = packfiles.other_names(mods_dir, by_hand, asked | wanted)
        self.old_files = sorted(n for n in by_hand - asked - wanted - same.keys() if _JAR.fullmatch(n) and (mods_dir / n).is_file())
        for name in self.old_files:
            self.say(f"  delete {name} yourself, from {mods_dir}: the server doesn't use it any more")
        state["by_hand"] = sorted(asked.union(self.old_files))
        # The modpack's own configs and scripts, from the pack's file on its site (#288)
        from .modpack import ModpackError
        try:
            if packfiles.sync(self.http, pack.get("pack_files"), game_dir, state, self.say, [_path(x) for x in wanted], keep) is None:
                pack["pack_files"] = dict(packfiles.UNKNOWN)
        except HashMismatch as e:
            raise JoinError(f"{pack['pack_files']['name']} didn't match its checksum, so its files weren't installed") from e
        except (ModpackError, HttpError, OSError) as e:
            raise JoinError(f"couldn't get the modpack's settings and scripts ({e}); try again") from e
        _write_json(manifest_path, {**state, "mods": sorted(wanted), "server": pack["name"], "synced": _now()})
        from .friendextras import enable_packs
        enable_packs(game_dir, [m for m in pack.get("mods", []) if m.get("extra")], tuple(gone_packs))
        return fetched, removed

    def leave_out(self, pack: dict, m: dict) -> None:
        """An extra without a build for this Minecraft, whose old file can't be had: the rest goes on without it. It
        stays in the friend's list, so the next update asks for it again (#767)."""
        self.say(f"  couldn't get {m['name']} just now: you get the rest, and the next update tries it again")
        pack["mods"] = [x for x in pack["mods"] if x is not m]

    def add_server(self, pack: dict, game_dir: Path) -> None:
        path = game_dir / "servers.dat"
        try:
            old = path.read_bytes() if path.exists() else None
            data = nbt.add_server(old, pack["name"], pack["address"])
        except nbt.NBTError:
            data = nbt.add_server(None, pack["name"], pack["address"])  # unreadable: start a fresh list
        tmp = path.with_name(".servers.dat.tmp")
        tmp.write_bytes(data)
        private.replace(tmp, path)

    def write_profiles(self, files: list[Path], pack: dict, slug: str, version: str, game_dir: Path) -> None:
        for f in files:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise JoinError(f"couldn't read {f.name} ({e}); open and close the Minecraft Launcher, then try again") from e
            profiles = data.setdefault("profiles", {})
            key = f"craft-conductor-{slug}"
            old = profiles.get(key, {})
            profiles[key] = {
                **old,
                "name": pack["name"],
                "type": "custom",
                "created": old.get("created", _now()),
                "lastUsed": _now(),  # the launcher selects the most recently used installation
                "lastVersionId": version,
                "gameDir": str(game_dir),
                "icon": pack.get("icon") or "Grass",
                "javaArgs": f"-Xmx{int(pack.get('memory_gb') or 4)}G -XX:+UseG1GC",
            }
            shutil.copyfile(f, f.with_name(f.name + ".craft-conductor-backup"))
            _write_json(f, data)

    def open_launcher(self) -> bool:
        """Best effort: start the Minecraft Launcher."""
        candidates: list[list[str]] = []
        if os.name == "nt":
            for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                         os.environ.get("LOCALAPPDATA") and os.path.join(os.environ["LOCALAPPDATA"], "Programs")):
                if base:
                    exe = Path(base) / "Minecraft Launcher" / "MinecraftLauncher.exe"
                    if exe.exists():
                        candidates.append([str(exe)])
            candidates.append(["explorer.exe", r"shell:AppsFolder\Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"])
        elif sys.platform == "darwin":
            candidates.append(["open", "-a", "Minecraft"])
        else:
            if shutil.which("minecraft-launcher"):
                candidates.append(["minecraft-launcher"])
            if shutil.which("flatpak"):
                candidates.append(["flatpak", "run", "com.mojang.Minecraft"])
        for cmd in candidates:
            try:
                with outside_bundle():
                    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     env=child_env())
                return True
            except OSError:
                continue
        return False

    # ------------------------------------------------------------- all
    def run(self, pack: dict | None = None, open_launcher: bool = True) -> dict:
        """Set up the official Minecraft Launcher."""
        pack = pack or self.fetch_pack()
        files = self.profiles()
        slug = server_slug(self.mc, pack)
        game_dir = self.mc / "craft-conductor" / slug
        self.check_free(pack, game_dir)
        game_dir.mkdir(parents=True, exist_ok=True)
        label = pack["loader"] if pack["loader"] == "vanilla" else f"{pack['loader']} {pack['loader_version']}"
        self.say(f"Setting up Minecraft {pack['minecraft']} ({label})")
        base = self.install_loader(pack)
        version = self.write_version(pack, base, slug)
        fetched, removed = self.sync_mods(pack, game_dir)
        if pack["address"]:
            self.add_server(pack, game_dir)
        self.write_profiles(files, pack, slug, version, game_dir)
        opened = self.open_launcher() if open_launcher else False
        return {"name": pack["name"], "mods": len(pack.get("mods", [])), "downloaded": fetched, "removed": removed,
                "manual": pack.get("manual", []), "game_dir": str(game_dir), "opened": opened,
                "quick_play": bool(pack["address"]) and _supports_quick_play(pack["minecraft"]), "address": pack["address"]}


    def remember(self, *files: Path) -> None:
        """A launcher's own files about the installation, written before the game's: put back when those can't be."""
        self.settings = {f: f.read_bytes() if f.is_file() else None for f in files}

    def run_targets(self, pack: dict, targets: list[str], open_after: bool = True,
                    prism_dir: Path | None = None, out_dir: Path | None = None) -> list[dict]:
        """Add the server to each chosen launcher. One failing doesn't stop the others."""
        from . import launchers, opener
        slug = server_slug(self.mc, pack)
        out_dir = out_dir or opener.downloads_dir()
        results, mods = [], pack.get("mods", [])
        for key in [t for t in launchers.KEYS if t in targets]:
            pack["mods"] = mods  # (one launcher may have a file that another one can't get: leave_out)
            label = launchers.LABELS[key]
            self.old_files = []
            self.say(f"{label}:")
            self.settings = {}
            try:
                if key == "minecraft":
                    self.remember(self.mc / "versions" / f"craft-conductor-{slug}" / f"craft-conductor-{slug}.json")
                    r = self.run(pack, open_launcher=open_after and len(targets) == 1)
                    r = {**r, "launcher": key, "where": r["game_dir"],
                         "message": f"added the \"{pack['name']}\" installation to the Minecraft Launcher"}
                elif key == "prism":
                    found = prism_dir or next((d for d in launchers.prism_dirs() if d.is_dir()), None)
                    if found is None:
                        raise JoinError("Prism Launcher isn't installed (or hasn't been opened yet)")
                    inst = launchers.prism_instances(found) / f"craft-conductor-{slug}"
                    self.check_free(pack, inst / ".minecraft")
                    self.remember(inst / "mmc-pack.json", inst / "instance.cfg")
                    r = launchers.install_prism(self, pack, slug, found)
                    if open_after and len(targets) == 1:
                        r["opened"] = launchers.open_prism(slug, pack["address"])
                elif key == "modrinth":
                    r = launchers.install_modrinth(self, pack, out_dir, open_it=open_after)
                else:
                    r = launchers.install_curseforge(self, pack, out_dir, open_it=open_after)
                r["ok"] = True
            except (JoinError, HttpError, OSError) as e:
                if site := site_error(e):  # (the page says it in words; the invite's secret isn't for a log)
                    log.warning("%s couldn't be set up: %s", label, re.sub(r"/join/[^/)\s]+", "/join/(invite)", site.full))
                for f, data in () if _download_failed(e) else self.settings.items():
                    with contextlib.suppress(OSError):
                        f.unlink(missing_ok=True) if data is None else f.write_bytes(data)
                why = e.__cause__ if isinstance(e, JoinError) else e
                if os.name == "nt" and isinstance(why, PermissionError) and key in ("minecraft", "prism"):
                    e = InUse()  # (Windows says no more than "Access is denied")
                r = {"launcher": key, "ok": False, "message": str(e)}
            r["label"], r["old_files"] = label, self.old_files
            self.say(f"  {'done: ' if r['ok'] else 'failed: '}{r['message']}")
            results.append(r)
        return results


def explain(pack: dict) -> str:
    n = len(pack.get("mods", []))
    loader = "plain Minecraft" if pack["loader"] == "vanilla" else f"{pack['loader'].capitalize()} {pack['loader_version']}"
    return "\n".join([
        f"This sets up your Minecraft to play on {pack['name']} ({pack['address']}):",
        f"  - adds \"{pack['name']}\" to your launcher: Minecraft {pack['minecraft']} with {loader}",
        f"  - downloads {n} mod{'' if n == 1 else 's'} from Modrinth/CurseForge into its own folder "
        "(your other worlds and installations aren't touched)",
        "  - puts the server in that installation's multiplayer list",
        "It never asks for your Microsoft password (the Minecraft Launcher signs you in) and sends",
        "nothing about you anywhere. Craft Conductor is open-source software that was written with the help of AI.",
    ])


def run_interactive(invite: Invite | None, confirm: bool = True, open_launcher: bool = True,
                    pack: dict | None = None, mc_dir: Path | None = None, targets: list[str] | None = None) -> int:
    """Set things up, printing progress. Either fetch the pack through ``invite``, or use
    ``pack`` (built from a server folder on this computer)."""
    joiner = Joiner(invite or Invite("localhost", 1, "local-" + "0" * 16), mc_dir=mc_dir)
    try:
        if pack is None:
            print(f"Contacting the server ({invite.host})...")
            pack = joiner.fetch_pack()
        else:
            pack = validate_pack(pack)
        print()
        print(explain(pack))
        print()
        if confirm:
            try:
                answer = input("Continue? [Y/n] ").strip().lower()
            except EOFError:
                answer = "y"
            if answer not in ("", "y", "yes"):
                print("Nothing was changed.")
                return 1
        started = time.monotonic()
        if targets and targets != ["minecraft"]:
            results = joiner.run_targets(pack, targets, open_after=open_launcher)
            print(f"\nDone in {time.monotonic() - started:.0f}s.")
            for r in results:
                print(f"  {r['label']}: {r['message']}")
            for m in pack.get("manual", []):
                print(f"  ! {m['name']} can't be downloaded automatically: get it from {m['url']}")
            return 0 if all(r["ok"] for r in results) else 1
        result = joiner.run(pack, open_launcher=open_launcher)
    except JoinError as e:
        print(f"\nCouldn't set things up: {e}")
        return 1
    except HttpError as e:
        print(f"\nA download failed: {e}")
        return 1
    print(f"\nDone in {time.monotonic() - started:.0f}s. {result['downloaded']} mod(s) downloaded"
          + (f", {result['removed']} old one(s) removed" if result["removed"] else "") + ".")
    for m in result["manual"]:
        print(f"  ! {m['name']} can't be downloaded automatically: get {m.get('filename') or 'it'} from\n"
              f"    {m['url']}\n    and put it in {result['game_dir']}{os.sep}mods")
    steps = ["Open the Minecraft Launcher" if not result["opened"] else "In the Minecraft Launcher",
             f"pick \"{result['name']}\" next to the Play button (it's already selected if the launcher was closed)",
             "press Play"]
    print("\n" + ", ".join(steps) + ".")
    print(f"Minecraft will join {result['address']} by itself." if result["quick_play"]
          else f"Then choose Multiplayer: {result['name']} is at the top of the list.")
    print("If the server updates, run this file again before playing to update your mods.")
    return 0
