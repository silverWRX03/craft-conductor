"""What other people's devices get: folders of this computer stay hidden from invited people, and connections are
shared out between addresses."""

import http.client
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as N

import pytest

from craft_conductor import access, web

from test_access import owner_ready
from test_remote import invite


def someone(hub, owner):
    """An invited person with every permission there is on alpha."""
    return invite(hub, owner, "Sam", {"alpha": sorted(access.CAPS)})[0]


def test_invited_people_dont_see_this_computers_folders(hub_env, monkeypatch, tmp_path):
    hub, c = hub_env
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))  # (everything of the test is in there)
    owner_ready(hub, c)
    d = hub.get("alpha")
    java = tmp_path / "Java" / "jdk-25.0.5.1+2" / "bin" / "java.exe"
    found = [N(path=str(java), source="folder", problem=None, info=N(major=21, arch="x64", vendor="", version="25.0.5.1"))]
    monkeypatch.setattr(d.m.java, "found", lambda *a, **k: found)
    away = someone(hub, c)
    here = str(tmp_path).lower()
    for path in ("/api/servers/alpha/setup", "/api/servers/alpha/java", "/api/servers/alpha/export", "/api/servers/alpha/status"):
        status, answer, _ = away.get(path)
        assert status == 200, (path, answer)
        assert here not in str(answer).lower().replace("\\\\", "\\"), path
    assert c.get("/api/servers/alpha/setup")[1]["server_dir"] == str(d.m.server_dir)  # (the owner does)
    assert c.get("/api/servers/alpha/java")[1]["found"][0]["path"] == str(java)
    shown = away.get("/api/servers/alpha/java")[1]["found"][0]
    assert shown["path"].startswith("~") and "25.0.5.1" in shown["path"] and shown["version"] == "25.0.5.1"

    def fails(q, b):
        raise ValueError(f"couldn't read {d.m.server_dir / 'x.json'} or {tmp_path / 'y'}")
    monkeypatch.setitem(hub.ui.api_for("alpha").routes, ("GET", "/api/java"), fails)
    assert away.get("/api/servers/alpha/java")[1]["error"].replace("/", "\\") == "couldn't read [server folder]\\x.json or ~\\y"
    assert str(tmp_path) in c.get("/api/servers/alpha/java")[1]["error"]


def test_a_java_is_chosen_by_the_name_an_invited_person_sees(hub_env, monkeypatch, tmp_path):
    hub, c = hub_env
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    owner_ready(hub, c)
    d = hub.get("alpha")
    major = d.m.lock.java_major
    javas = [str(folder / "Java" / "bin" / "java.exe") for folder in (tmp_path, d.m.config.root)]
    monkeypatch.setattr(d.m.java, "found", lambda *a, **k: [N(path=java, source="folder", problem=None, info=N(
        major=major, arch="x64", vendor="", version=str(major))) for java in javas])
    away = someone(hub, c)
    shown = [x["path"] for x in away.get("/api/servers/alpha/java")[1]["found"]]
    assert [x.replace("/", "\\") for x in shown] == ["~\\Java\\bin\\java.exe", "[server folder]\\Java\\bin\\java.exe"]
    for name, java in zip(shown, javas):
        status, answer, _ = away.post("/api/servers/alpha/java/use", {"version": "auto", "path": name})
        assert status == 200, answer
        assert d.m.config.java_versions[major] == java  # (the real path is what's kept)
    assert away.post("/api/servers/alpha/java/use", {"version": "auto", "path": "~/elsewhere/java"})[0] == 400


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has no 127.0.0.2 of its own")
def test_each_address_has_its_share_of_the_connections(hub_env, monkeypatch):
    hub, _ = hub_env
    monkeypatch.setattr(web, "is_loopback", lambda address: address == "127.0.0.1")  # (127.0.0.2: someone else's)

    class Small(web._Server):
        MAX_CONNECTIONS, MAX_PER_ADDRESS = 6, 3
    door = Small(("127.0.0.1", 0), hub.ui.handler_class)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    at = door.server_address
    silent, conn = [], None

    def is_open(s):
        s.settimeout(0.3)
        try:
            return s.recv(1) != b""
        except (TimeoutError, socket.timeout):
            return True
        except OSError:
            return False
    try:
        for _ in range(8):
            silent.append(socket.create_connection(at, timeout=5, source_address=("127.0.0.2", 0)))
        time.sleep(0.3)
        assert sum(map(is_open, silent)) == 3
        for _ in range(2):  # (this computer's own: a tunnel's visitors)
            silent.append(socket.create_connection(at, timeout=5))
        conn = http.client.HTTPConnection(*at, timeout=10)
        conn.request("GET", "/api/auth")
        assert conn.getresponse().status == 200
        for s in silent:
            s.close()
        until = time.monotonic() + 10
        while door._per_address and time.monotonic() < until:
            time.sleep(0.05)
        assert door._per_address == {}  # (every place given back)
        for _ in range(5):  # one after another, kept open: its own idle one gives its place
            s = http.client.HTTPConnection(*at, timeout=10, source_address=("127.0.0.2", 0))
            silent.append(s)
            s.request("GET", "/api/auth")
            r = s.getresponse()
            assert r.status == 200 and r.read()
    finally:
        for s in [*silent, *([conn] if conn else [])]:
            s.close()
        door.shutdown()
        door.server_close()
