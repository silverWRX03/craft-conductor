"""Reaching the control panel from outside (item 15): Tailscale, Cloudflare's quick tunnel, the
"which program is this?" check, the password reset's code, and the safety rules a power user may
switch off.

The tunnels' headers below are what each one really sent (checked 2026-10-16, through
``tailscale serve`` and a ``cloudflared`` quick tunnel to a program that printed them); names and
addresses are replaced by made-up ones.
"""

from __future__ import annotations

import io
import json
import re
import socket
import threading
import time
import types
import urllib.request
from pathlib import Path

import pytest

from craft_conductor import cloudflare, config as configmod, peer, tailscale, tunnels
from craft_conductor.tunnel import AgentError

from test_hub import login, reset_here
from test_remote import STRONG, as_other_device
from test_web import Client, wait_for

TS_NAME = "pc.example-tailnet.ts.net"
CF_NAME = "brave-otter-lake-moon.trycloudflare.com"
WORKS = "2026-10-16T00:05:00Z INF Registered tunnel connection connIndex=0 connection=0000 event=0 ip=192.0.2.1 location=fra03 protocol=quic"
REAL_STATUS = tailscale.status  # (conftest puts a stand-in there for every test; its program is one here)

# What `tailscale serve` passed on (a visitor's own X-Forwarded-For was replaced, its own
# Tailscale-User-Login removed), and what Cloudflare's quick tunnel did (its X-Forwarded-For keeps
# what the visitor sent in front; a visitor's own Cf-Connecting-Ip is refused at Cloudflare).
TAILSCALE = {"Host": TS_NAME, "Tailscale-Headers-Info": "https://tailscale.com/s/serve-headers",
             "Tailscale-User-Login": "someone@example.com", "Tailscale-User-Name": "someone",
             "X-Forwarded-For": "100.101.102.103", "X-Forwarded-Host": TS_NAME, "X-Forwarded-Proto": "https"}
# Through Funnel (checked 2026-10-17, from the internet): no identity, the visitor's own
# X-Forwarded-For and Tailscale-User-Login replaced or removed, Host passed on as sent.
FUNNEL = {"Host": TS_NAME, "Tailscale-Funnel-Request": "?1", "X-Forwarded-For": "198.51.100.20",
          "X-Forwarded-Host": TS_NAME, "X-Forwarded-Proto": "https"}
CLOUDFLARE = {"Host": CF_NAME, "Cdn-Loop": "cloudflare; loops=1; subreqs=1", "Cf-Connecting-Ip": "198.51.100.7",
              "Cf-Ipcountry": "US", "Cf-Ray": "8f00000000000000-OMA", "Cf-Visitor": '{"scheme":"https"}',
              "Cf-Warp-Tag-Id": "00000000-0000-0000-0000-000000000000", "Cf-Worker": "trycloudflare.com",
              "X-Forwarded-For": "1.2.3.4,198.51.100.7", "X-Forwarded-Proto": "https"}


def at(c, port, headers):
    """A client that talks to the control panel's way in on ``port``, as that tunnel would."""
    door = Client(f"http://127.0.0.1:{port}")
    door.call = (lambda f: (lambda m, p, body=None, headers_=None, raw=None:
                            f(m, p, body, {**headers, **(headers_ or {})}, raw)))(door.call)
    return door


def call(client, method, path, body=None, headers=None):
    return client.call(method, path, body, headers)


def pin_owner(c):
    login(c)
    assert c.post("/api/auth/change", {"mode": "pin", "secret": "2468"})[0] == 200


# ------------------------------------------------------------- which program
def test_a_connection_from_this_program_is_a_person_here():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    with srv, socket.create_connection(srv.getsockname()):
        conn, addr = srv.accept()
        with conn:
            prog = peer.program(addr, srv.getsockname()[1])
            if prog is None:
                pytest.skip("this system doesn't say which program opened a connection")
            assert prog.name.startswith("python") and not prog.other_account
            assert peer.a_person_here(addr, srv.getsockname()[1])
    assert not peer.a_person_here(("10.0.0.2", 50000), 8765)   # (not this computer at all)
    assert not peer.a_person_here(("127.0.0.1", 1), 2)        # (no such connection)


def test_tunnel_programs_and_programs_that_cant_be_told_arent_here(monkeypatch):
    for name in ("playit.exe", "playitd-service.exe", "playit", "cloudflared.exe", "tailscaled", "ngrok",
                 "ssh.exe", "sshd", "frpc"):
        assert peer.is_tunnel(name), name
    for name in ("chrome.exe", "msedge", "firefox", "Safari", "python3"):
        assert not peer.is_tunnel(name), name
    cases = [peer.Program(1, r"C:\Program Files\playit_gg\bin\playit.exe"),
             peer.Program(1, "/usr/bin/cloudflared"),
             peer.Program(1, other_account=True),             # (a service: Windows won't say which)
             peer.Program(1, "/usr/bin/firefox", other_account=True),
             peer.Program(1, ""), None]
    for prog in cases:
        monkeypatch.setattr(peer, "program", lambda peer_, port, p=prog: p)
        assert not peer.a_person_here(("127.0.0.1", 5), 8765), prog
    monkeypatch.setattr(peer, "program", lambda *a: (_ for _ in ()).throw(OSError("no")))
    assert not peer.a_person_here(("127.0.0.1", 5), 8765)
    monkeypatch.setattr(peer, "program", lambda *a: peer.Program(1, r"C:\Program Files\Google\Chrome\chrome.exe"))
    assert peer.a_person_here(("127.0.0.1", 5), 8765)


def test_linux_connection_table_is_read(tmp_path, monkeypatch):
    """/proc/net/tcp: the connection's account, then the process holding its socket."""
    import os
    import sys
    if sys.byteorder != "little" or not hasattr(os, "readlink"):
        pytest.skip("written for a little-endian computer")
    proc = tmp_path / "proc"
    (proc / "net").mkdir(parents=True)
    uid = os.geteuid() if hasattr(os, "geteuid") else 1000
    monkeypatch.setattr(os, "geteuid", lambda: uid, raising=False)
    # 127.0.0.1:51000 -> 127.0.0.1:8765 (0x1F8D), inode 4242; and one of another account's
    (proc / "net" / "tcp").write_text(
        "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        # (an earlier connection on the same port, still closing: Linux reuses loopback ports that soon)
        "   2: 0100007F:C738 0100007F:223D 06 00000000:00000000 03:00000000 00000000     0        0 0 3\n"
        f"   0: 0100007F:C738 0100007F:223D 01 00000000:00000000 00:00000000 00000000  {uid}        0 4242 1\n"
        f"   1: 0100007F:C739 0100007F:223D 01 00000000:00000000 00:00000000 00000000  {uid + 1}        0 4343 1\n")
    (proc / "net" / "tcp6").write_text("header\n")
    links = {str(proc / "77" / "fd" / "3"): "socket:[4242]", str(proc / "77" / "exe"): "/usr/bin/firefox"}
    (proc / "77" / "fd").mkdir(parents=True)
    (proc / "77" / "fd" / "1").write_text("")   # (closed while it's looked at: skipped, not the whole process)
    (proc / "77" / "fd" / "3").write_text("")

    def readlink(p):
        if str(p) not in links:
            raise FileNotFoundError(p)
        return links[str(p)]
    monkeypatch.setattr(os, "readlink", readlink)
    import ipaddress
    found = peer._linux(ipaddress.ip_address("127.0.0.1"), 0xC738, 8765, proc=proc)
    assert found == peer.Program(77, "/usr/bin/firefox")
    other = peer._linux(ipaddress.ip_address("127.0.0.1"), 0xC739, 8765, proc=proc)
    assert other.other_account
    # The browser polls with a new connection every couple of seconds: the process that held the
    # last one is looked at first, not every file of every process again (CC-018).
    for pid in range(10, 40):
        (proc / str(pid) / "fd").mkdir(parents=True)
    looked = []
    holds = peer._holds
    monkeypatch.setattr(peer, "_holds", lambda p, t: looked.append(p.name) or holds(p, t))
    assert peer._linux(ipaddress.ip_address("127.0.0.1"), 0xC738, 8765, proc=proc) == peer.Program(77, "/usr/bin/firefox")
    assert looked == ["77"]


def test_linux_reads_the_connection_table_again_when_it_moved(tmp_path, monkeypatch, caplog):
    """Linux's table is read a page at a time and can change between pages: a row missed or read
    twice is read again, not taken as "not on this computer" (a 403 at sign-in, #466). When it's
    still not there once, the log says what was seen."""
    import ipaddress
    import logging
    import os
    import sys
    if sys.byteorder != "little" or not hasattr(os, "readlink"):
        pytest.skip("written for a little-endian computer")
    proc = tmp_path / "proc"
    uid = os.geteuid() if hasattr(os, "geteuid") else 1000
    monkeypatch.setattr(os, "geteuid", lambda: uid, raising=False)
    row = f"   0: 0100007F:C738 0100007F:223D 01 00000000:00000000 00:00000000 00000000  {uid}        0 4242 1\n"
    reads = iter(["header\n", "header\n" + row])  # (missed, then there)
    monkeypatch.setattr(peer, "_holder", lambda target, proc: peer.Program(77, "/usr/bin/firefox") if target == "socket:[4242]" else None)
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: next(reads) if self.name == "tcp" else
                        ("header\n" if self.name == "tcp6" else real(self, *a, **k)))
    ip = ipaddress.ip_address("127.0.0.1")
    assert peer._linux(ip, 0xC738, 8765, proc=proc) == peer.Program(77, "/usr/bin/firefox")
    # (a row read twice in one go is one connection)
    reads = iter(["header\n" + row + row])
    assert peer._linux(ip, 0xC738, 8765, proc=proc) == peer.Program(77, "/usr/bin/firefox")
    reads = iter(["header\n"] * 3)
    with caplog.at_level(logging.INFO, logger="craft_conductor.peer"):
        assert peer._linux(ip, 0xC738, 8765, proc=proc) is None
    assert "found 0 times" in caplog.text


# ------------------------------------------- a tunnel that adds no header (playit.gg)
def test_a_tunnel_that_adds_no_header_isnt_this_computer(hub_env, monkeypatch):
    """playit.gg's tunnels pass the connection on as it is: it comes from 127.0.0.1, with a Host the
    visitor chose. The connection's program tells it apart: no PIN, no reset, no local-only
    action, and its visitors can't lock out the person at the computer."""
    hub, c = hub_env
    pin_owner(c)
    from craft_conductor import web
    here = {"yes": True}
    real = peer.a_person_here
    monkeypatch.setattr(peer, "a_person_here", lambda addr, port: here["yes"] and real(addr, port))
    here["yes"] = False
    tunnel = Client(c.base)
    assert tunnel.get("/api/auth")[1]["local"] is False
    assert tunnel.post("/api/login", {"password": "2468"})[0] == 403
    assert tunnel.post("/api/auth/reset-code", {})[0] == 403
    assert tunnel.post("/api/auth/reset-local", {})[0] == 403
    assert not (hub.home / web.RESET_FILE).exists()
    for _ in range(6):
        tunnel.post("/api/login", {"password": "wrong"})
    here["yes"] = True
    me = Client(c.base)
    assert me.get("/api/auth")[1]["local"] is True
    assert me.post("/api/login", {"password": "2468"})[0] == 200   # (not locked out by them)
    tunnel.cookie = me.cookie   # (even signed in, a local-only action isn't for them)
    here["yes"] = False
    status, body, _ = tunnel.post("/api/hub/open", {"what": "home"})
    assert status == 403 and "own computer" in body["error"]


# --------------------------------------------------------------- Tailscale
@pytest.fixture
def tailscale_door(hub_env):
    hub, c = hub_env
    pin_owner(c)
    assert c.post("/api/auth/change", {"mode": "password", "secret": STRONG})[0] == 200
    port = hub.ui.doors.open("tailscale")
    hub.ui.doors.hosts["tailscale"] = TS_NAME
    return hub, c, port


def test_tailscale_requests_are_from_elsewhere(tailscale_door):
    hub, c, port = tailscale_door
    ts = at(c, port, TAILSCALE)
    info = ts.get("/api/auth")[1]
    assert info["local"] is False
    assert ts.post("/api/auth/reset-code", {})[0] == 403 and ts.post("/api/auth/reset-local", {})[0] == 403
    # The visitor names the computer itself: Tailscale passes Host on as sent, so it's refused here.
    assert call(ts, "GET", "/api/auth", headers={"Host": "localhost"})[0] == 421
    assert call(ts, "GET", "/api/auth", headers={"Host": "127.0.0.1"})[0] == 421
    assert ts.post("/api/login", {"password": STRONG})[0] == 200
    assert ts.get("/api/hub")[0] == 200
    status, _, headers = at(c, port, TAILSCALE).call("POST", "/api/login", {"password": STRONG})
    assert "Secure" in headers["Set-Cookie"]   # (its address is HTTPS)
    status, body, _ = ts.call("POST", "/api/hub/open", {"what": "home"})
    assert status == 403 and "own computer" in body["error"]


def test_tailscale_visitors_are_told_apart(tailscale_door):
    hub, c, port = tailscale_door
    one = at(c, port, TAILSCALE)
    for _ in range(5):
        assert one.post("/api/login", {"password": "wrong"})[0] == 401
    assert one.post("/api/login", {"password": STRONG})[0] == 429
    other = at(c, port, {**TAILSCALE, "X-Forwarded-For": "100.101.102.104"})
    assert other.post("/api/login", {"password": STRONG})[0] == 200   # (another device of yours)
    assert Client(c.base).post("/api/login", {"password": STRONG})[0] == 200  # (and this computer)
    # Funnel's visitors are told apart by their internet address too (Tailscale replaces theirs).
    stranger = at(c, port, {**FUNNEL, "X-Forwarded-For": "203.0.113.5"})
    for _ in range(5):
        stranger.post("/api/login", {"password": "wrong"})
    assert stranger.post("/api/login", {"password": STRONG})[0] == 429
    assert stranger.get("/api/auth")[1]["local"] is False
    assert at(c, port, FUNNEL).post("/api/login", {"password": STRONG})[0] == 200          # (another visitor)
    assert at(c, port, {**TAILSCALE, "X-Forwarded-For": "203.0.113.5"}).post("/api/login", {"password": STRONG})[0] == 200
    assert call(at(c, port, FUNNEL), "GET", "/api/auth", headers={"Host": "localhost"})[0] == 421


def test_tailscale_headers_sent_to_the_usual_port_are_not_believed(tailscale_door):
    """Only Tailscale's own way in believes what Tailscale says: anyone (a playit.gg visitor, say)
    can send those headers to the usual port, and choosing a new X-Forwarded-For each time
    mustn't get them past the limit."""
    hub, c, port = tailscale_door
    for i in range(6):
        Client(c.base).call("POST", "/api/login", {"password": "wrong"},
                            {**TAILSCALE, "Host": "127.0.0.1", "X-Forwarded-For": f"100.64.0.{i}"})
    status, _, _ = Client(c.base).call("POST", "/api/login", {"password": STRONG}, {"Via": "1.1 proxy", "Host": "127.0.0.1"})
    assert status == 429


def test_a_serve_from_an_earlier_version_moves_to_tailscales_door(hub_env):
    hub, c = hub_env
    calls = []
    panel = hub.ui.httpd.server_address[1]

    def status(port):
        return {"installed": True, "running": True, "name": TS_NAME, "serving": port == panel, "funnel": False}

    def serve(port, funnel):
        calls.append((port, funnel))
        return {"ok": True}
    hub.ui.doors.resume(status, serve)
    door = hub.ui.doors.port("tailscale")
    assert calls == [(door, False)] and door != panel
    assert hub.ui.doors.saved_tailscale() == {"port": door, "name": TS_NAME, "funnel": False}
    # Next start: the same door again, and Tailscale left as it is. (No request goes through the door
    # before it's closed: on Windows a connection just closed can keep its port taken for a while, and
    # the door would then move, as in the test below.)
    hub.ui.doors.close("tailscale")
    calls.clear()
    hub.ui.doors.resume(status, serve)
    assert hub.ui.doors.port("tailscale") == door and calls == []
    assert at(c, door, TAILSCALE).get("/api/auth")[0] == 200


def test_tailscales_door_moves_when_its_port_is_taken_and_tailscale_follows(hub_env):
    hub, c = hub_env
    calls = []

    def serve(port, funnel):
        calls.append((port, funnel))
        return {"ok": True}
    hub.ui.doors.tailscale_on(TS_NAME, False, serve)
    door = hub.ui.doors.port("tailscale")
    hub.ui.doors.close("tailscale")
    calls.clear()
    # Next start: another program has the door's port by then.
    with socket.socket() as other:
        other.bind(("127.0.0.1", door))
        other.listen()
        hub.ui.doors.resume(lambda port: {}, serve)
        moved = hub.ui.doors.port("tailscale")
        assert moved != door and calls == [(moved, False)]
        assert hub.ui.doors.saved_tailscale() == {"port": moved, "name": TS_NAME, "funnel": False}
    assert at(c, moved, TAILSCALE).get("/api/auth")[0] == 200


def test_tailscales_door_waits_a_moment_for_its_port_and_stays(hub_env):
    # Windows can keep a port taken a moment after it was closed (at a restart, or in CI: the test
    # above moved the door then), so the door tries its port again for a moment before it moves.
    hub, c = hub_env
    calls = []

    def serve(port, funnel):
        calls.append((port, funnel))
        return {"ok": True}
    hub.ui.doors.tailscale_on(TS_NAME, False, serve)
    door = hub.ui.doors.port("tailscale")
    hub.ui.doors.close("tailscale")
    calls.clear()
    other = socket.socket()
    other.bind(("127.0.0.1", door))
    other.listen()
    threading.Timer(0.3, other.close).start()
    hub.ui.doors.resume(lambda port: {}, serve)
    assert hub.ui.doors.port("tailscale") == door and calls == []
    assert at(c, door, TAILSCALE).get("/api/auth")[0] == 200


NEW_NAME = "newpc.tail1234.ts.net"


@pytest.fixture
def renamed(monkeypatch):
    """Tailscale's own answers after the computer was renamed there: what's served is still kept under the old name.
    ``serve`` puts it under the one it has now, like the real one."""
    now = {"name": NEW_NAME, "web": {}, "funnel": {}}

    def run(args, timeout=8):
        out = {"BackendState": "Running", "Self": {"DNSName": now["name"] + "."}} if args[0] == "status" else {
            "TCP": {"443": {"HTTPS": True}}, "Web": now["web"], "AllowFunnel": now["funnel"]}
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(out), stderr="")

    def serve(port, funnel=False):
        now["web"][now["name"] + ":443"] = {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{port}"}}}
        now["funnel"].pop(now["name"] + ":443", None)
        if funnel:
            now["funnel"][now["name"] + ":443"] = True
        return {"ok": True, "message": "", "enable_url": None}
    monkeypatch.setattr(tailscale, "_run", run)
    monkeypatch.setattr(tailscale, "exe", lambda: "tailscale")
    monkeypatch.setattr(tailscale, "serve", serve)
    monkeypatch.setattr(tailscale, "status", REAL_STATUS)
    return now


def test_the_secure_address_after_the_computer_is_renamed_in_tailscale(hub_env, renamed):
    """The page said Ready with the new name, and nothing answered there (#732)."""
    hub, c = hub_env
    login(c)
    assert c.post("/api/auth/change", {"mode": "password", "secret": STRONG})[0] == 200
    renamed["name"] = TS_NAME
    assert c.post("/api/hub/phone/tailscale", {"on": True})[1]["url"] == f"https://{TS_NAME}/"
    door = hub.ui.doors.port("tailscale")
    info = c.get("/api/hub/phone?tailscale=1")[1]
    assert info["secure_url"] == f"https://{TS_NAME}/" and info["tailscale"]["serving"]
    renamed["name"] = NEW_NAME
    info = c.get("/api/hub/phone?tailscale=1")[1]
    assert info["secure_url"] is None and not info["tailscale"]["serving"]  # (the page offers to turn it on)
    assert c.post("/api/hub/phone/tailscale", {"on": True})[1]["url"] == f"https://{NEW_NAME}/"
    assert c.get("/api/hub/phone?tailscale=1")[1]["secure_url"] == f"https://{NEW_NAME}/"
    assert hub.ui.doors.port("tailscale") == door and hub.ui.doors.saved_tailscale()["name"] == NEW_NAME
    assert at(c, door, {**TAILSCALE, "Host": NEW_NAME}).get("/api/auth")[0] == 200
    assert at(c, door, TAILSCALE).get("/api/auth")[0] != 200  # (only its own address, as before)


@pytest.mark.parametrize("saved,allowed", [(False, False), (False, True), (True, True), (True, False)])
def test_the_next_start_follows_the_computers_new_name(hub_env, renamed, saved, allowed):
    """On the internet too (Funnel) only while the owner allows that."""
    hub, c = hub_env
    doors, funnel = hub.ui.doors, saved and allowed
    hub.web.accept_risks = ["tailscale-funnel"] if allowed else []
    renamed["name"] = TS_NAME
    doors.tailscale_on(TS_NAME, saved, tailscale.serve)
    door = doors.port("tailscale")
    doors.close("tailscale")
    renamed["name"] = NEW_NAME
    st = tailscale.status(door)
    assert not st["serving"] and not st["funnel"]  # (not on the internet under this name)
    doors.resume(tailscale.status, tailscale.serve)
    door = doors.port("tailscale")
    assert doors.saved_tailscale() == {"port": door, "name": NEW_NAME, "funnel": funnel}
    st = tailscale.status(door)
    assert st["serving"] and st["funnel"] is funnel
    assert at(c, door, {**TAILSCALE, "Host": NEW_NAME}).get("/api/auth")[0] == 200


@pytest.mark.parametrize("name", [TS_NAME, NEW_NAME])
def test_the_secure_address_answers_before_tailscale_does_at_a_start(hub_env, renamed, name):
    """It can take a while to say this computer's name: the address from before works until then."""
    hub, c = hub_env
    doors, seen = hub.ui.doors, []
    renamed["name"] = TS_NAME
    doors.tailscale_on(TS_NAME, False, tailscale.serve)
    doors.close("tailscale")

    def slow(port):
        seen.append(at(c, port, TAILSCALE).get("/api/auth")[0])
        renamed["name"] = name
        return tailscale.status(port)
    doors.resume(slow, tailscale.serve)
    port = doors.port("tailscale")
    assert seen == [200] and at(c, port, {**TAILSCALE, "Host": name}).get("/api/auth")[0] == 200
    assert name == TS_NAME or at(c, port, TAILSCALE).get("/api/auth")[0] == 421


def test_the_secure_address_switched_off_before_tailscale_answers_at_a_start(hub_env, renamed):
    hub, c = hub_env
    doors, calls = hub.ui.doors, []
    renamed["name"] = TS_NAME
    doors.tailscale_on(TS_NAME, False, tailscale.serve)
    doors.close("tailscale")

    def slow(port):
        doors.tailscale_off(lambda funnel: None)
        renamed["name"] = NEW_NAME
        return tailscale.status(port)
    doors.resume(slow, lambda *a: calls.append(a) or {"ok": True})
    assert calls == [] and doors.saved_tailscale() == {} and doors.hosts == {} and doors.port("tailscale") is None


def test_a_start_before_tailscale_is_connected_keeps_the_name(hub_env, renamed):
    hub, c = hub_env
    doors = hub.ui.doors
    doors.tailscale_on(TS_NAME, False, tailscale.serve)
    doors.close("tailscale")
    saved, calls = doors.saved_tailscale(), []
    renamed["name"] = ""
    doors.resume(tailscale.status, lambda *a: calls.append(a) or {"ok": True})
    assert doors.hosts["tailscale"] == TS_NAME
    if doors.port("tailscale") == saved["port"]:  # (Windows can keep the port taken for a while: it moves then)
        assert calls == [] and doors.saved_tailscale() == saved


def test_tailscale_serve_and_funnel_commands(monkeypatch):
    seen = []

    class P:
        def __init__(self, argv, **kw):
            seen.append(argv)
            self.stdout = io.StringIO("")

        def poll(self):
            return 0

        def wait(self, *a):
            return 0

        def kill(self):
            pass
    monkeypatch.setattr(tailscale, "exe", lambda: "/usr/bin/tailscale")
    monkeypatch.setattr(tailscale.subprocess, "Popen", P)
    assert tailscale.serve(23456)["ok"] and tailscale.serve(23456, funnel=True)["ok"]
    assert seen == [["/usr/bin/tailscale", "serve", "--bg", "--https=443", "http://127.0.0.1:23456"],
                    ["/usr/bin/tailscale", "funnel", "--bg", "--https=443", "http://127.0.0.1:23456"]]


# --------------------------------------------------------------- Cloudflare
class FakeCloudflared:
    """Stands in for cloudflared: says its address like the real one, and stops when told."""
    instances: list = []

    def __init__(self, argv, **kw):
        self.argv, self.kw = argv, kw
        self.pid = 4242
        self._done = threading.Event()
        self._r, self._ws = socket.socketpair()
        self.stdout = self._r.makefile("r", encoding="utf-8")
        self._w = self._ws.makefile("w", encoding="utf-8")
        self._w.write("2026-10-16T00:00:00Z INF Requesting new quick Tunnel on trycloudflare.com...\n")
        self._w.write(f"2026-10-16T00:00:03Z INF |  https://{CF_NAME}                    |\n")
        self._w.flush()
        FakeCloudflared.instances.append(self)

    def poll(self):
        return 0 if self._done.is_set() else None

    def wait(self, timeout=None):
        if not self._done.wait(timeout if timeout is not None else 30):
            import subprocess
            raise subprocess.TimeoutExpired("cloudflared", timeout)
        return 0

    def terminate(self):
        self._w.close()
        self._ws.close()
        self._done.set()

    kill = terminate


@pytest.fixture
def cloudflare_door(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    assert c.post("/api/auth/change", {"mode": "password", "secret": STRONG})[0] == 200
    tools = hub.ui.doors.tools()
    (tools / cloudflare.program_path(tools).name).write_bytes(b"cloudflared")
    (tools / cloudflare.STATE).write_text(json.dumps({"version": "2026.10.1", "sha256": cloudflare._sha256(cloudflare.program_path(tools))}))
    monkeypatch.setattr(cloudflare, "_check", lambda path, check=None: None)
    FakeCloudflared.instances.clear()
    real = cloudflare.QuickTunnel
    monkeypatch.setattr(cloudflare, "QuickTunnel", lambda *a, **kw: real(*a, **{**kw, "popen": FakeCloudflared}))
    return hub, c


def test_the_quick_tunnel_opens_for_hours_and_its_requests_are_from_elsewhere(cloudflare_door, monkeypatch):
    hub, c = cloudflare_door
    monkeypatch.setenv("TUNNEL_URL", "http://127.0.0.1:1")         # (cloudflared's own settings: never passed on)
    monkeypatch.setenv("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", "not-a-real-key")
    status, info, _ = c.post("/api/hub/cloudflare/start", {})
    assert status == 200 and info["running"] and info["address"] == f"https://{CF_NAME}"
    assert abs(info["ends"] - (time.time() + cloudflare.HOURS * 3600)) < 60
    p = FakeCloudflared.instances[-1]
    port = hub.ui.doors.port("cloudflare")
    assert p.argv[1:] == ["tunnel", "--config", str(hub.ui.doors.tools() / "cloudflared-config.yml"), "--no-autoupdate",
                          "--metrics", "127.0.0.1:0", "--url", f"http://127.0.0.1:{port}"]
    assert "TUNNEL_URL" not in p.kw["env"] and "CRAFT_CONDUCTOR_CURSEFORGE_API_KEY" not in p.kw["env"]
    assert "shell" not in p.kw and port != hub.ui.httpd.server_address[1]
    cf = at(c, port, CLOUDFLARE)
    assert cf.get("/api/auth")[1]["local"] is False
    assert cf.post("/api/auth/reset-code", {})[0] == 403 and cf.post("/api/auth/reset-local", {})[0] == 403
    assert call(cf, "GET", "/api/auth", headers={"Host": "localhost"})[0] == 421
    # Visitors are told apart by Cloudflare's Cf-Connecting-Ip, not the X-Forwarded-For they wrote.
    for _ in range(5):
        cf.post("/api/login", {"password": "wrong"})
    assert cf.post("/api/login", {"password": STRONG})[0] == 429
    assert at(c, port, {**CLOUDFLARE, "Cf-Connecting-Ip": "198.51.100.8"}).post("/api/login", {"password": STRONG})[0] == 200
    assert Client(c.base).post("/api/login", {"password": STRONG})[0] == 200
    # Stop: the door closes with it.
    assert c.post("/api/hub/cloudflare/stop", {})[1]["running"] is False
    wait_for(lambda: hub.ui.doors.port("cloudflare") is None)
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/auth", timeout=3)


def test_the_ways_in_left_open_are_told(cloudflare_door, monkeypatch):
    """"Allow access from phones and other computers" switches off the home network only: Tailscale and the Cloudflare
    link have switches of their own, so the page is told which of them still let devices in (#569)."""
    hub, c = cloudflare_door
    off = []
    monkeypatch.setattr(tailscale, "unserve", lambda funnel=False: off.append(funnel) or True)
    ways = lambda: c.get("/api/hub/remote")[1]["ways_in"]
    assert ways() == []
    hub.ui.doors.tailscale_on(TS_NAME, False, lambda port, funnel: {"ok": True})
    assert c.post("/api/hub/cloudflare/start", {})[0] == 200
    assert ways() == ["tailscale", "cloudflare"]
    assert c.post("/api/hub/network", {"enabled": False})[0] == 200
    assert ways() == ["tailscale", "cloudflare"] and c.get("/api/hub/remote")[1]["configured"] is False
    assert c.post("/api/hub/phone/tailscale", {"on": False})[0] == 200
    assert off == [False] and ways() == ["cloudflare"]
    assert c.post("/api/hub/cloudflare/stop", {})[0] == 200
    wait_for(lambda: ways() == [])


def test_the_quick_tunnel_closes_by_itself_after_its_hours(cloudflare_door, tmp_path):
    hub, c = cloudflare_door
    ended = []
    q = cloudflare.QuickTunnel("cloudflared", 1, tmp_path / "c.yml", on_end=lambda t, why: ended.append(why),
                               popen=FakeCloudflared, hours=0.5 / 3600)
    assert q.wait(5) == f"https://{CF_NAME}"
    wait_for(lambda: ended == ["time"])
    assert not q.running()


def test_a_tunnel_that_closed_on_time_says_so_on_the_page_and_in_the_bell(cloudflare_door, monkeypatch):
    """Not only in the command window: the card says when it closed, and the owner's bell has it (#323)."""
    hub, c = cloudflare_door
    real = cloudflare.QuickTunnel
    monkeypatch.setattr(cloudflare, "QuickTunnel", lambda *a, **kw: real(*a, **{**kw, "popen": FakeCloudflared, "hours": 0.5 / 3600}))
    pushed = []
    monkeypatch.setattr(type(hub.push), "notify", lambda self, *a, **kw: pushed.append((a, kw)))
    before = time.time()
    status, info, _ = c.post("/api/hub/cloudflare/start", {})
    assert status == 200 and info["running"] and info["closed"] is None
    wait_for(lambda: c.get("/api/hub/cloudflare")[1]["closed"])
    info = c.get("/api/hub/cloudflare")[1]
    assert not info["running"] and before - 1 <= info["closed"] <= time.time() + 1
    assert not info["error"]
    notices = [n for n in c.get("/api/hub")[1]["notices"] if "Cloudflare tunnel closed after" in n["message"]]
    assert len(notices) == 1 and notices[0]["sid"] == ""
    assert pushed and pushed[0][1]["kind"] == "tunnel" and "off the internet again" in pushed[0][0][1]
    # Opened again: the old close isn't shown any more.
    status, info, _ = c.post("/api/hub/cloudflare/start", {})
    assert info["closed"] is None


def test_the_quick_tunnel_needs_a_strong_password(hub_env):
    hub, c = hub_env
    login(c)
    status, body, _ = c.post("/api/hub/cloudflare/start", {})
    assert status == 400 and "strong password" in body["error"]


def test_the_quick_tunnel_is_the_owners(cloudflare_door):
    from craft_conductor import access
    for path in ("/api/hub/cloudflare/start", "/api/hub/cloudflare/stop", "/api/hub/cloudflare/download", "/api/hub/risks"):
        assert access.hub_route_need("POST", path) == access.OWNER, path


RELEASE = {"tag_name": "2026.10.1", "body": "### SHA256 Checksums:\n```\ncloudflared-windows-amd64.exe: " + "a" * 64
           + "\ncloudflared-linux-amd64: " + "b" * 64 + "\n```",
           "assets": [{"name": "cloudflared-windows-amd64.exe", "size": 55325120, "digest": "sha256:" + "a" * 64,
                       "browser_download_url": cloudflare.RELEASE_DOWNLOADS + "2026.10.1/cloudflared-windows-amd64.exe"},
                      {"name": "cloudflared-linux-amd64", "size": 40227032, "digest": "sha256:" + "c" * 64,
                       "browser_download_url": cloudflare.RELEASE_DOWNLOADS + "2026.10.1/cloudflared-linux-amd64"}]}


def test_cloudflared_comes_only_from_cloudflares_release_with_matching_checksums():
    a = cloudflare.release_asset(RELEASE, "cloudflared-windows-amd64.exe")
    assert a["sha256"] == "a" * 64 and a["url"].startswith("https://github.com/cloudflare/cloudflared/releases/download/")
    with pytest.raises(AgentError, match="doesn't match"):   # (GitHub's and the release notes' differ)
        cloudflare.release_asset(RELEASE, "cloudflared-linux-amd64")
    bad = json.loads(json.dumps(RELEASE))
    bad["assets"][0]["browser_download_url"] = "https://example.com/cloudflared.exe"
    with pytest.raises(AgentError, match="isn't where it should be"):
        cloudflare.release_asset(bad, "cloudflared-windows-amd64.exe")
    bad = json.loads(json.dumps(RELEASE))
    del bad["assets"][0]["digest"]
    with pytest.raises(AgentError, match="no checksum"):
        cloudflare.release_asset(bad, "cloudflared-windows-amd64.exe")
    bad = json.loads(json.dumps(RELEASE))
    bad["assets"][0]["size"] = 1 << 30
    with pytest.raises(AgentError, match="size"):
        cloudflare.release_asset(bad, "cloudflared-windows-amd64.exe")
    with pytest.raises(AgentError, match="didn't look right"):
        cloudflare.release_asset({**RELEASE, "tag_name": "../x"}, "cloudflared-windows-amd64.exe")
    assert cloudflare.asset_name("Windows", "AMD64") == "cloudflared-windows-amd64.exe"
    assert cloudflare.asset_name("Linux", "aarch64") == "cloudflared-linux-arm64"
    assert cloudflare.asset_name("Darwin", "arm64") is None   # (Homebrew on a Mac)


class FakeHttp:
    def __init__(self, release, content):
        self.release, self.content, self.downloads = release, content, []

    def get_json(self, url, **kw):
        assert url == cloudflare.RELEASE_API
        return self.release

    def download(self, url, dest, sha256=None, max_bytes=None, progress=None):
        import hashlib
        self.downloads.append(url)
        dest.write_bytes(self.content)
        if hashlib.sha256(self.content).hexdigest() != sha256:
            dest.unlink()
            raise ValueError("checksum mismatch")
        return dest


def test_a_cloudflared_download_is_checked_and_nothing_bad_is_kept(tmp_path):
    import hashlib
    tmp_path = tmp_path / "tools"
    tmp_path.mkdir()
    good = b"the real cloudflared"
    release = json.loads(json.dumps(RELEASE))
    digest = hashlib.sha256(good).hexdigest()
    release["assets"][0]["digest"] = "sha256:" + digest
    release["body"] = release["body"].replace("a" * 64, digest)
    name = "cloudflared-windows-amd64.exe"
    with pytest.raises(ValueError):   # (changed on the way)
        cloudflare.download(FakeHttp(release, b"something else"), tmp_path, name=name, check=lambda p: None)
    assert not cloudflare.installed(tmp_path) and not list(tmp_path.iterdir())

    def unsigned(path):
        raise AgentError("cloudflared's signature isn't valid, so it wasn't run")
    if cloudflare.os.name == "nt":
        with pytest.raises(AgentError, match="signature"):
            cloudflare.download(FakeHttp(release, good), tmp_path, name=name, check=unsigned)
        assert not cloudflare.installed(tmp_path)
    path = cloudflare.download(FakeHttp(release, good), tmp_path, name=name, check=lambda p: None)
    assert path.read_bytes() == good and cloudflare.installed(tmp_path)["version"] == "2026.10.1"
    assert cloudflare.verify(tmp_path, check=lambda p: None) == str(path)
    path.write_bytes(b"changed afterwards")
    with pytest.raises(AgentError, match="changed since"):
        cloudflare.verify(tmp_path, check=lambda p: None)


def test_nothing_is_downloaded_until_the_button(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    asked = []
    monkeypatch.setattr(cloudflare, "download", lambda *a, **kw: asked.append(1))
    info = c.get("/api/hub/cloudflare")[1]
    assert not info["installed"] and info["hours"] == 4 and info["downsides"] and not asked
    assert c.post("/api/hub/cloudflare/download", {})[0] == 200
    wait_for(lambda: asked == [1])


def test_cloudflared_signer_is_cloudflare():
    seen = {}

    def run(args):
        seen["args"] = args
        return json.dumps({"status": "Valid", "subject": 'CN="Cloudflare, Inc.", O="Cloudflare, Inc.", L=San Francisco, C=US'})
    from craft_conductor.tunnel import check_signature
    check_signature("x.exe", run=run, signer=cloudflare.SIGNER)
    with pytest.raises(AgentError, match="isn't signed by Cloudflare"):
        check_signature("x.exe", run=lambda a: json.dumps({"status": "Valid", "subject": "CN=Someone, O=Someone"}),
                        signer=cloudflare.SIGNER, whose="Cloudflare", what="cloudflared", done="run")
    assert seen["args"][0].replace("\\", "/").lower().endswith("system32/windowspowershell/v1.0/powershell.exe")
    # (it answers in UTF-8, as the firewall's read does: a signer or folder with accents is read right, #150)
    import base64
    from craft_conductor.firewall import UTF8_OUTPUT
    assert base64.b64decode(seen["args"][-1]).decode("utf-16-le").startswith(UTF8_OUTPUT)


# --------------------------------------------------------- the reset's code
def test_the_reset_needs_the_code_from_the_file(hub_env):
    hub, c = hub_env
    pin_owner(c)
    me = Client(c.base)
    assert me.post("/api/auth/reset-local", {"code": "AAAA-BBBB"})[0] == 401
    first = me.post("/api/auth/reset-code", {})[1]["file"]
    old = re.search(r"[A-Z0-9]{4}-[A-Z0-9]{4}", Path(first).read_text()).group(0)
    assert Path(first).parent == hub.home and "works once, for 10 minutes" in Path(first).read_text()
    me.post("/api/auth/reset-code", {})   # (a new code: the old one stops)
    assert me.post("/api/auth/reset-local", {"code": old})[0] == 401
    hub.ui.reset_code = (hub.ui.reset_code[0], time.time() - 1)   # (ten minutes later)
    code = hub.ui.reset_code[0]
    assert me.post("/api/auth/reset-local", {"code": code})[0] == 401
    assert reset_here(me)[0] == 200
    assert me.post("/api/login", {"password": "PASSWORD"})[0] == 200


def test_wrong_reset_codes_are_limited(hub_env):
    hub, c = hub_env
    me = Client(c.base)
    me.post("/api/auth/reset-code", {})
    for _ in range(4):
        assert me.post("/api/auth/reset-local", {"code": "WRONG-CODE"})[0] == 401
    code = hub.ui.reset_code[0]
    assert me.post("/api/auth/reset-local", {"code": "WRONG-CODE"})[0] == 401
    assert me.post("/api/auth/reset-local", {"code": code})[0] == 429


# ------------------------------------------------ safety rules switched off
def test_a_safety_rule_is_switched_off_only_at_this_computer_and_back_on_anywhere(hub_env):
    hub, c = hub_env
    login(c)
    assert c.post("/api/auth/change", {"mode": "password", "secret": STRONG})[0] == 200
    away = as_other_device(Client(c.base))
    assert away.post("/api/login", {"password": STRONG})[0] == 200
    status, body, _ = away.post("/api/hub/risks", {"name": "no-sign-in-limit", "on": True})
    assert status == 403 and "own computer" in body["error"]
    info = c.post("/api/hub/risks", {"name": "no-sign-in-limit", "on": True})[1]
    assert {r["name"]: r["on"] for r in info["risks"]}["no-sign-in-limit"]
    assert hub.web.accept_risks == ["no-sign-in-limit"]
    assert json.loads((hub.state_dir / "hub.json").read_text())["web"]["accept_risks"] == ["no-sign-in-limit"]
    assert away.post("/api/hub/risks", {"name": "no-sign-in-limit", "on": False})[0] == 200
    assert hub.web.accept_risks == []
    assert c.post("/api/hub/risks", {"name": "made-up", "on": True})[0] == 400
    from craft_conductor import access
    assert access.hub_route_need("GET", "/api/hub/risks") == access.OWNER


def test_safety_rules_from_craft_conductor_toml(tmp_path):
    root = tmp_path / "s"
    root.mkdir()
    path = root / configmod.CONFIG_NAME
    path.write_text(configmod.render_template("fabric", "latest").replace(
        "[web]\n", '[web]\naccept_risks = ["any-port", "no-such-rule", "reset-without-code"]\n', 1))
    web = configmod.load(root).web
    assert web.accept_risks == ["reset-without-code", "any-port"] == web.risks_in_file
    path.write_text(path.read_text().replace('accept_risks = ["any-port", "no-such-rule", "reset-without-code"]',
                                             'accept_risks = "any-port"'))
    with pytest.raises(configmod.ConfigError):
        configmod.load(root)


def test_risks_set_in_the_file_cant_be_undone_on_the_page(hub_env):
    hub, c = hub_env
    login(c)
    hub.web.risks_in_file = ["any-port"]
    hub.web.accept_risks = ["any-port"]
    status, body, _ = c.post("/api/hub/risks", {"name": "any-port", "on": False})
    assert status == 409 and "craft-conductor.toml" in body["error"]


def test_weak_remote_password_allows_a_pin_but_never_the_default(hub_env):
    hub, c = hub_env
    login(c)
    away = as_other_device(Client(c.base))
    assert away.post("/api/login", {"password": "PASSWORD"})[0] == 403
    assert c.post("/api/hub/risks", {"name": "weak-remote-password", "on": True})[0] == 200
    assert away.post("/api/login", {"password": "PASSWORD"})[0] == 403   # (never the default)
    assert c.post("/api/auth/change", {"mode": "pin", "secret": "2468"})[0] == 200
    assert away.post("/api/login", {"password": "2468"})[0] == 200
    assert c.post("/api/hub/network", {"enabled": True})[0] == 200    # (and the network, with a PIN)


def test_no_sign_in_limit_and_reset_without_code(hub_env):
    hub, c = hub_env
    pin_owner(c)
    assert c.post("/api/hub/risks", {"name": "no-sign-in-limit", "on": True})[0] == 200
    other = Client(c.base)
    for _ in range(8):
        assert other.post("/api/login", {"password": "1111"})[0] == 401
    assert other.post("/api/login", {"password": "2468"})[0] == 200
    assert other.post("/api/hub/risks", {"name": "reset-without-code", "on": True})[0] == 200
    assert other.get("/api/auth")[1]["reset_code"] is False
    assert Client(c.base).post("/api/auth/reset-local", {})[0] == 200   # (still only at this computer)


def test_funnel_only_when_its_rule_is_off(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    assert c.post("/api/auth/change", {"mode": "password", "secret": STRONG})[0] == 200
    status, body, _ = c.post("/api/hub/phone/tailscale", {"on": True, "funnel": True})
    assert status == 403 and "Advanced" in body["error"]
    served = []
    monkeypatch.setattr(tailscale, "status", lambda port: {"installed": True, "running": True, "name": TS_NAME,
                                                           "serving": False, "funnel": False})
    monkeypatch.setattr(tailscale, "serve", lambda port, funnel=False: served.append((port, funnel)) or {"ok": True})
    assert c.post("/api/hub/risks", {"name": "tailscale-funnel", "on": True})[0] == 200
    assert c.post("/api/hub/phone/tailscale", {"on": True, "funnel": True})[1]["ok"]
    assert served == [(hub.ui.doors.port("tailscale"), True)]


LEFT = ["2026-10-16T00:10:00Z ERR  error=\"Incoming request ended abruptly: context canceled\" connIndex=0 event=1 ingressRule=0 "
        "originService=http://127.0.0.1:47000",
        "2026-10-16T00:10:00Z ERR Request failed error=\"Incoming request ended abruptly: context canceled\" connIndex=0 "
        "dest=https://made-up-name.trycloudflare.com/api/status event=0 ip=192.0.2.1 type=http",
        "2026-10-16T00:10:00Z ERR failed to serve incoming request error=\"Failed to proxy HTTP: context canceled\""]


@pytest.mark.parametrize("lines,reason", [
    ([WORKS], ""),
    ([WORKS, "2026-10-16T00:06:00Z WRN Your version is outdated"], ""),
    (["2026-10-16T00:04:00Z ERR Failed to dial a quic connection error=\"timeout\"", WORKS], ""),  # (it worked after that)
    ([WORKS, "2026-10-16T00:06:00Z ERR Initiating shutdown error=\"lost\"", "2026-10-16T00:06:01Z INF Metrics server stopped"],
     "Initiating shutdown error=\"lost\""),
    ([WORKS, "panic: out of memory"], "panic: out of memory"),
    ([WORKS, *LEFT], ""),  # (a visitor who closed the page while it loaded)
    ([WORKS, "2026-10-16T00:06:00Z ERR Initiating shutdown error=\"lost\"", *LEFT], "Initiating shutdown error=\"lost\"")])
def test_a_cloudflare_tunnel_that_ends_by_itself_gives_a_reason_only_when_there_is_one(cloudflare_door, monkeypatch, lines, reason):
    """The last line of cloudflared's log was given as the reason, whatever it said (#733)."""
    hub, c = cloudflare_door
    said = []
    monkeypatch.setattr(type(hub.push), "notify", lambda self, title, body, **kw: said.append(body))
    assert c.post("/api/hub/cloudflare/start", {})[0] == 200
    f = FakeCloudflared.instances[-1]
    f._w.write("".join(x + "\n" for x in lines))
    f._w.flush()
    f.terminate()
    wait_for(lambda: said)
    assert said == [f"The Cloudflare tunnel stopped: {reason}" if reason else "The Cloudflare tunnel stopped."]
    assert c.get("/api/hub/cloudflare")[1]["error"] == (reason or said[0])
