from __future__ import annotations

import hashlib
import json
import os
import socket
import stat
import sys
import textwrap
import urllib.parse
from pathlib import Path

import pytest

from craft_conductor import config as configmod, opener
from craft_conductor.http import HashMismatch, HttpError
from craft_conductor.loaders.base import Loader, Runtime
from craft_conductor.minecraft import MANIFEST_URL, Mojang
from craft_conductor.mods.modrinth import API as MODRINTH

if os.name == "nt":
    # No test opens a folder, a file or a browser on the computer it runs on. (One that looks at what's opened puts its own
    # in place of these.) As a program that opened it: nothing is raised, and the tests go on.
    _spawn = opener._spawn
    opener._spawn = lambda cmd: True if cmd[0] == "explorer.exe" else _spawn(cmd)
    os.startfile = lambda *a, **kw: None

FAKE_SERVER = textwrap.dedent("""\
    import sys, pathlib
    mods = pathlib.Path("mods")
    bad = [p.name for p in mods.iterdir() if p.name.startswith("crash") and p.name.endswith(".jar")] if mods.is_dir() else []
    if bad:
        print("[Server thread/ERROR]: mod failed to load", flush=True)
        print(f"\tat com.example.Mod.init(Mod.java:1) [{bad[0]}:?]", flush=True)
        sys.exit(1)
    print("[12:00:00] [Server thread/INFO]: Done (0.1s)! For help, type \\"help\\"", flush=True)
    for line in sys.stdin:
        cmd = line.strip()
        if cmd == "list":
            print("[12:00:01] [Server thread/INFO]: There are 0 of a max of 20 players online:", flush=True)
        elif cmd.startswith("save-all"):
            print("[12:00:01] [Server thread/INFO]: Saving the game (this may take a moment!)", flush=True)
            print("[12:00:01] [Server thread/INFO]: Saved the game", flush=True)
        elif cmd == "stop":
            print("[12:00:02] [Server thread/INFO]: Stopping the server", flush=True)
            sys.exit(0)
""")


class FakeHttp:
    """Serves canned JSON and file bodies keyed by URL."""

    def __init__(self):
        self.json: dict[str, object] = {}
        self.files: dict[str, bytes] = {}
        self.posts: dict[str, object] = {}
        self.downloads: list[str] = []

    def get_text(self, url, headers=None, limit=0):
        texts = getattr(self, "texts", {})
        if url not in texts:
            raise HttpError(url, 404, "HTTP 404")
        return texts[url]

    def pin(self, netloc, fp):  # the real client checks the certificate; nothing to connect to here
        self.pins = {**getattr(self, "pins", {}), netloc: fp}

    def get_json(self, url, params=None, headers=None, cache=True):
        full = url + ("?" + urllib.parse.urlencode(params) if params else "")
        for key in (full, url):
            if key in self.json:
                value = self.json[key]
                if isinstance(value, Exception):
                    raise value
                if callable(value):  # answers depending on the query
                    value = value(params or {})
                return json.loads(json.dumps(value))
        raise HttpError(full, 404, "HTTP 404")

    def post_json(self, url, body, headers=None):
        handler = self.posts.get(url)
        if handler is None:
            return {}
        return handler(body) if callable(handler) else handler

    def patch_json(self, url, body, headers=None):
        handler = getattr(self, "patches", {}).get(url)
        if handler is None:
            raise HttpError(url, 404, "HTTP 404")
        return handler(body) if callable(handler) else handler

    def final_url(self, url, headers=None):
        return getattr(self, "redirects", {}).get(url, url)

    def get_range(self, url, start, length, headers=None):
        if url not in self.files:
            raise HttpError(url, 404, "HTTP 404")
        data = self.files[url]
        self.ranged = getattr(self, "ranged", 0) + 1  # (how many parts were asked for)
        part = data[start:start + length] if start >= 0 else data[-length:]
        return part, len(data)

    def download(self, url, dest: Path, sha1=None, sha512=None, headers=None, sha256=None, max_bytes=None,
                 progress=None):
        if url not in self.files:
            raise HttpError(url, 404, "HTTP 404")
        data = self.files[url]
        if max_bytes is not None and len(data) > max_bytes:
            from craft_conductor.http import TooBig
            raise TooBig(url)
        if sha1 and hashlib.sha1(data).hexdigest() != sha1:
            raise HashMismatch(url)
        if sha256 and hashlib.sha256(data).hexdigest() != sha256:
            raise HashMismatch(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if progress:
            progress(len(data), len(data))
        self.downloads.append(url)
        return dest


class FakeMojang(Mojang):
    def __init__(self, http: FakeHttp, releases: list[str]):
        super().__init__(http)
        self.set_releases(releases)

    def set_releases(self, releases: list[str]) -> None:
        versions = []
        for i, v in enumerate(releases):
            url = f"https://meta.test/{v}.json"
            versions.append({"id": v, "type": "release", "url": url,
                             "releaseTime": f"2025-01-{i + 1:02d}T00:00:00+00:00"})
            self.http.json[url] = {"javaVersion": {"majorVersion": 21},
                                   "downloads": {"server": {"url": f"https://files.test/{v}/server.jar"}}}
        versions.append({"id": "99w01a", "type": "snapshot", "url": "https://meta.test/99w01a.json",
                         "releaseTime": "2026-01-01T00:00:00+00:00"})
        self.http.json["https://meta.test/99w01a.json"] = {
            "javaVersion": {"majorVersion": 21}, "downloads": {"server": {"url": "https://files.test/99w01a/server.jar"}}}
        self.http.json[MANIFEST_URL] = {"latest": {"release": releases[-1]}, "versions": list(reversed(versions))}


class FakeLoader(Loader):
    name = "fabric"
    mod_loaders = ("fabric",)

    def __init__(self, http, mojang, supported: set[str] | None = None):
        super().__init__(http, mojang)
        self.supported = supported
        self.installs: list[str] = []

    def latest_version(self, minecraft):
        if self.supported is not None and minecraft not in self.supported:
            return None
        return f"loader-{minecraft}"

    def install(self, minecraft, version, dest, java):
        self.installs.append(minecraft)
        (dest / "fake_server.py").write_text(FAKE_SERVER)
        (dest / f"runtime-{minecraft}.txt").write_text(version)
        return Runtime(files=["fake_server.py", f"runtime-{minecraft}.txt"], launch=["fake_server.py"])


class ModrinthFixture:
    """Build Modrinth API responses for fake projects."""

    def __init__(self, http: FakeHttp):
        self.http = http
        self.versions: dict[str, list[dict]] = {}
        self.slugs: dict[str, str] = {}

    def project(self, pid: str, slug: str | None = None, title: str | None = None, server_side="required",
                client_side="required", loaders=()):
        slug = slug or pid.lower()
        body = {"id": pid, "slug": slug, "title": title or pid, "server_side": server_side, "client_side": client_side,
                "loaders": list(loaders)}
        self.http.json[f"{MODRINTH}/project/{pid}"] = body
        self.http.json[f"{MODRINTH}/project/{slug}"] = body
        projects = [p for p in self.http.json.get(f"{MODRINTH}/projects", []) if p["id"] != pid]
        self.http.json[f"{MODRINTH}/projects"] = projects + [body]  # the batch lookup
        self.versions[pid] = []
        self.slugs[pid] = slug
        self._publish(pid)

    def version(self, pid: str, number: str, game_versions: list[str], deps: list[str] = (),
                version_type="release", filename: str | None = None, content: bytes | None = None,
                loaders=("fabric",)):
        vid = f"{pid}-{number}"
        filename = filename or f"{pid}-{number}.jar"
        content = content if content is not None else f"{pid} {number}".encode()
        url = f"https://cdn.modrinth.com/data/{pid}/versions/{vid}/{filename}"
        self.http.files[url] = content
        n = len(self.versions[pid])
        self.versions[pid].append({
            "id": vid, "project_id": pid, "version_number": number, "version_type": version_type,
            "game_versions": list(game_versions), "loaders": list(loaders),
            "date_published": f"2025-02-{n + 1:02d}T00:00:00Z",
            "files": [{"url": url, "filename": filename, "primary": True,
                       "hashes": {"sha1": hashlib.sha1(content).hexdigest()}}],
            "dependencies": [{"project_id": d, "dependency_type": "required"} for d in deps],
        })
        self.http.json[f"{MODRINTH}/version/{vid}"] = self.versions[pid][-1]  # (one build, by its id)
        self._publish(pid)
        return content

    def _publish(self, pid):
        url = f"{MODRINTH}/project/{pid}/version?" + urllib.parse.urlencode({"loaders": json.dumps(["fabric"])})
        self.http.json[url] = list(reversed(self.versions[pid]))

        def serve(params, pid=pid):  # like Modrinth: filtered by loaders and game_versions
            loaders = set(json.loads(params.get("loaders", "[]")))
            games = set(json.loads(params.get("game_versions", "[]")))
            return [v for v in reversed(self.versions[pid]) if (not loaders or loaders & set(v["loaders"]))
                    and (not games or games & set(v["game_versions"]))]
        self.http.json[f"{MODRINTH}/project/{pid}/version"] = serve
        # (Modrinth takes a project's slug where it takes its id)
        self.http.json[f"{MODRINTH}/project/{self.slugs.get(pid, pid)}/version"] = serve


@pytest.fixture(autouse=True)
def java_store(tmp_path, monkeypatch):
    """Each test has its own shared Java folder, and doesn't find the Java of the computer it runs on."""
    from craft_conductor import java as javamod
    store = tmp_path / "java-store"
    monkeypatch.setattr(javamod, "default_store", lambda: store)
    monkeypatch.setattr(javamod, "install_folders", lambda: [])
    monkeypatch.setattr(javamod, "GRACE", 0)
    monkeypatch.delenv("JAVA_HOME", raising=False)
    return store


@pytest.fixture(autouse=True)
def notice_accepted(tmp_path, monkeypatch):
    """Keep tests away from the real user config, with the first-run notice already accepted."""
    from craft_conductor import notice
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("APPDATA", raising=False)
    notice.accept(None, by="cli")


@pytest.fixture(autouse=True)
def own_home(tmp_path, monkeypatch):
    """Each test has its own Craft Conductor home: never the real one's shared Java notes
    (``.craft-conductor/java/servers``) or the key that locks backups (lockbox.py)."""
    monkeypatch.setenv("CRAFT_CONDUCTOR_HOME", str(tmp_path / "craft-conductor-home"))


@pytest.fixture(autouse=True)
def no_wait_for_copies(monkeypatch):
    """A server folder a test puts there is all there: it's taken up at once (test_half_copied.py has its own)."""
    from craft_conductor.hub import Hub
    monkeypatch.setattr(Hub, "COPY_WAIT", 0, raising=False)


@pytest.fixture(autouse=True)
def no_real_programdata(tmp_path, monkeypatch):
    """ProgramData is the test's own: the uninstall never plans (or deletes) this computer's real
    shared Java in C:\\ProgramData (test_java sets its own too)."""
    from craft_conductor import uninstall
    monkeypatch.setenv("ProgramData", str(tmp_path / "ProgramData"))
    monkeypatch.setattr(uninstall, "PROGRAM_DATA", str(tmp_path / "ProgramData"))


@pytest.fixture(autouse=True)
def no_real_relay(monkeypatch):
    """Tests never report to, or read from, the real mod-conflict relay (test_conflicts sets its own)."""
    monkeypatch.setenv("CRAFT_CONDUCTOR_CONFLICTS_URL", "off")


@pytest.fixture(autouse=True)
def no_real_prism(monkeypatch):
    """Tests never open this computer's Prism Launcher: a friend's setup that works opens it. (Its real commands are
    this fixture's value.)"""
    from craft_conductor import launchers
    commands = launchers.prism_command
    monkeypatch.setattr(launchers, "prism_command", lambda instance_id, address: [])
    return commands


def _no_tailscale():
    return None


@pytest.fixture(autouse=True)
def no_real_tailscale(monkeypatch):
    """Tests never ask this computer's Tailscale (its name would show in screenshots), and never change it; a
    test that needs Tailscale sets its own status."""
    from craft_conductor import tailscale
    # Its program isn't found, for good rather than for one test: a control panel looks at its Tailscale address
    # in the background as it starts, and on a busy computer that can be after the test's stand-ins are gone. One
    # test's door then became the address of the real Tailscale.
    tailscale.exe = _no_tailscale
    monkeypatch.setattr(tailscale, "status", lambda port: {"installed": False, "running": False, "name": "",
                                                           "serving": False, "funnel": False})


@pytest.fixture(autouse=True)
def no_real_firewall(monkeypatch):
    """Check my setup doesn't read this computer's Windows Firewall in tests (test_firewall fakes it)."""
    from craft_conductor import firewall
    monkeypatch.setattr(firewall, "read", lambda timeout=30, fresh=False: None)


@pytest.fixture
def http():
    return FakeHttp()


@pytest.fixture
def modrinth(http):
    return ModrinthFixture(http)


FAKE_JAVA = textwrap.dedent("""\
    import platform, runpy, sys
    args = sys.argv[1:]
    if "-version" in args:
        if "-XshowSettings:properties" in args:
            print("Property settings:", file=sys.stderr)
            print("    java.version = 21.0.4", file=sys.stderr)
            print("    os.arch = " + platform.machine().lower(), file=sys.stderr)
        print('openjdk version "21.0.4" 2024-07-16', file=sys.stderr)
        sys.exit(0)
    while args and args[0].startswith("-"):  # JVM flags
        args.pop(0)
    sys.argv = args
    runpy.run_path(args[0], run_name="__main__")
    """)


@pytest.fixture
def fake_java(tmp_path):
    """A stand-in `java` that runs the Python "server" it is given."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "fakejava.py").write_text(FAKE_JAVA)
    if os.name == "nt":
        path = bindir / "java.bat"
        path.write_text(f'@"{sys.executable}" "{bindir / "fakejava.py"}" %*\r\n')
    else:
        path = bindir / "java"
        path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{bindir / "fakejava.py"}" "$@"\n')
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


@pytest.fixture
def make_config(tmp_path, fake_java):
    def make(mods=(), minecraft="1.21.1", **updates):
        root = tmp_path / "root"
        root.mkdir(exist_ok=True)
        text = configmod.render_template("fabric", minecraft)
        text = text.replace('default = "java"', f'default = {json.dumps(str(fake_java))}')
        text = text.replace("warn_minutes = [10, 5, 1]", "warn_minutes = []")
        text = text.replace('startup_timeout = "10m"', 'startup_timeout = "30s"')
        for key, value in updates.items():
            text = text.replace(f"\n{key} = ", f"\n{key} = {json.dumps(value)}  # ", 1)
        (root / "craft-conductor.toml").write_text(text)
        for spec in mods:
            configmod.append_mod(root / "craft-conductor.toml", spec)
        server = root / "server"
        server.mkdir(exist_ok=True)
        (server / "eula.txt").write_text("eula=true\n")
        return configmod.load(root)
    return make


@pytest.fixture
def fake_template(monkeypatch, fake_java):
    """configure() writes a fresh craft-conductor.toml; point it at the fake java with short timeouts."""
    real = configmod.render_template

    def render(loader, minecraft):
        text = real(loader, minecraft).replace('default = "java"', f"default = {json.dumps(str(fake_java))}")
        return text.replace("warn_minutes = [10, 5, 1]", "warn_minutes = []") \
                   .replace('startup_timeout = "10m"', 'startup_timeout = "30s"')
    monkeypatch.setattr(configmod, "render_template", render)


_SHARE_KEY: list[dict] = []


@pytest.fixture
def hub_env(tmp_path, http, modrinth, fake_template, monkeypatch):
    """A running hub with an installed server (alpha) and an unfinished one (main)."""
    import threading
    from craft_conductor import config as configmod, setup as setupmod, tlscert
    from craft_conductor.hub import Hub
    # The friends' download's key, made once for every test: a new one is a pure-Python RSA prime search on the
    # hub's thread (seconds on a slow computer, and random), while the test signs in (#546). tlscert.py has its own tests.
    if not _SHARE_KEY:
        _SHARE_KEY.append(tlscert.generate_key())
    monkeypatch.setattr(tlscert, "generate_key", lambda bits=tlscert.KEY_BITS: dict(_SHARE_KEY[0]))
    from test_manager import manager, update
    from test_web import Client, wait_for
    modrinth.project("FAPI", "fabric-api", "Fabric API")
    modrinth.version("FAPI", "0.1", ["1.21.1"])
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    home = tmp_path / "home"
    # An installed server in servers/alpha, and a never-finished one in the home folder (craft-conductor 0.1-0.3).
    alpha = home / "servers" / "alpha"
    setupmod.configure(alpha, setupmod.SetupSpec.from_dict({"loader": "fabric", "minecraft": "1.21.1",
                                                            "motd": "Alpha", "accept_eula": True}))
    assert update(manager(configmod.load(alpha), http, ["1.21.1"])).ok
    setupmod.configure(home, setupmod.SetupSpec.from_dict({"loader": "fabric", "accept_eula": True}))
    setupmod.mark_pending(home)

    hub = Hub(home, make_manager=lambda cfg: manager(cfg, http, ["1.21.1"]), http=http, tick=0.1)
    hub._save_locations(hub.locations())  # (the first-use folders page answered: tests of it ask again)
    hub.web.port = 0
    # Friends' downloads on a port of the test's own: never the real one (8766), which Craft Conductor running
    # on this computer has, and which tests run side by side would share.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        share_port = s.getsockname()[1]
    hub._update_hub_file(lambda data: data.__setitem__("share", {"port": share_port, "address": ""}))
    t = threading.Thread(target=hub.run, daemon=True)
    t.start()
    wait_for(lambda: hub.ui is not None and hub.ui.httpd is not None)
    yield hub, Client(hub.ui.url.rstrip("/"))
    hub.stop_requested.set()
    t.join(30)
