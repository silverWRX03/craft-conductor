"""The control panel keeps a connection open for the browser's next request (#460): with one connection per
request, a page's 30-odd files and its status every two seconds each took a new one, and a busy computer ran
out of them now and then (a stylesheet or script then didn't load: "net::ERR_NO_BUFFER_SPACE").
"""
import http.client
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from craft_conductor import web


def _ended(sock) -> bool:
    """The connection is over: it was closed (b""), or, with a request still unread in it, reset (macOS, #545)
    or aborted (Windows, error 10053)."""
    try:
        return sock.recv(100) == b""
    except (ConnectionResetError, ConnectionAbortedError):
        return True


def _get(conn, path="/"):
    conn.request("GET", path)
    r = conn.getresponse()
    return r.status, r.getheader("Connection"), r.read()


def test_a_connection_is_kept_open_for_the_next_request(hub_env):
    hub, _ = hub_env
    conn = http.client.HTTPConnection("127.0.0.1", hub.ui.httpd.server_address[1], timeout=10)
    try:
        status, connection, page = _get(conn)
        assert status == 200 and connection != "close" and b"<html" in page.lower()
        first = conn.sock
        for _ in range(3):  # (the page's files, then a status: all on the same connection)
            assert _get(conn, "/style.css")[0] == 200
            assert _get(conn, "/api/status")[0] in (200, 401)
        assert conn.sock is first
    finally:
        conn.close()


def test_kept_open_connections_end_with_their_listener(hub_env):
    """Network access switched off (the listener on the network closed for one on this computer only), or a
    tunnel's way in closed: a connection a phone already had mustn't go on working."""
    hub, _ = hub_env
    door = web._Server(("127.0.0.1", 0), hub.ui.handler_class)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    conn = http.client.HTTPConnection("127.0.0.1", door.server_address[1], timeout=10)
    try:
        assert _get(conn)[0] == 200  # (kept open, waiting for the next request)
        door.shutdown()
        door.server_close()
        conn.sock.settimeout(5)
        assert conn.sock.recv(1) == b""  # closed at once, not after the 15 seconds a quiet one gets
    finally:
        conn.close()
    # and one that sends a request right then isn't answered on it
    door = web._Server(("127.0.0.1", 0), hub.ui.handler_class)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    s = socket.create_connection(("127.0.0.1", door.server_address[1]), timeout=10)
    try:
        s.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        answer = b""
        while b"</html>" not in answer.lower():
            answer += s.recv(65536)
        door.closing = True  # (the listener closes just as the next request comes)
        s.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        assert _ended(s)  # (and not answered)
    finally:
        s.close()
        door.shutdown()
        door.server_close()


def test_a_request_body_not_read_closes_the_connection(hub_env):
    """What's left of a body that wasn't read (too large, refused) would be taken for the next request."""
    hub, _ = hub_env
    s = socket.create_connection(("127.0.0.1", hub.ui.httpd.server_address[1]), timeout=10)
    try:
        s.sendall(b"POST /api/login HTTP/1.1\r\nHost: localhost\r\nX-CRAFT-CONDUCTOR: 1\r\n"
                  b"Content-Length: %d\r\n\r\n{}" % (web.MAX_JSON + 1))
        answer = b""
        while chunk := s.recv(4096):
            answer += chunk
        assert answer.startswith(b"HTTP/1.1 413") and b"\r\nConnection: close\r\n" in answer
    finally:
        s.close()
    # two lengths, or a body sent in chunks: where it ends is unsure, so it's the connection's last request
    for odd in (b"Content-Length: 2\r\nContent-Length: 40\r\n\r\n{}", b"Transfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n"):
        s = socket.create_connection(("127.0.0.1", hub.ui.httpd.server_address[1]), timeout=10)
        try:
            s.sendall(b"POST /api/logout HTTP/1.1\r\nHost: localhost\r\nX-CRAFT-CONDUCTOR: 1\r\n" + odd)
            answer = b""
            while chunk := s.recv(4096):
                answer += chunk
            assert answer.startswith(b"HTTP/1.1 ") and b"\r\nConnection: close\r\n" in answer, answer[:300]
        finally:
            s.close()


def test_a_kept_open_connection_gives_its_place_to_a_new_one(hub_env):
    """Connections kept open for a next request don't use up the places (MAX_CONNECTIONS): with every place taken,
    one that's only waiting is closed for a new one. One answering a request keeps its place."""
    hub, _ = hub_env

    class Small(web._Server):
        MAX_CONNECTIONS = 2
    door = Small(("127.0.0.1", 0), hub.ui.handler_class)
    threading.Thread(target=door.serve_forever, daemon=True).start()
    port = door.server_address[1]
    kept = [http.client.HTTPConnection("127.0.0.1", port, timeout=10) for _ in range(2)]
    try:
        for conn in kept:
            assert _get(conn)[0] == 200  # (both places taken, waiting for a next request)
        wait = time.monotonic() + 5
        while not all(h.waiting for h in list(door._handlers)) and time.monotonic() < wait:
            time.sleep(0.02)
        new = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            assert _get(new)[0] == 200
        finally:
            new.close()
        closed = 0
        for conn in kept:
            conn.sock.settimeout(5)
            try:
                closed += conn.sock.recv(1) == b""
            except (TimeoutError, socket.timeout):
                pass
        assert closed >= 1
    finally:
        for conn in kept:
            conn.close()
        door.shutdown()
        door.server_close()


def test_a_quiet_connection_is_closed_after_a_while(hub_env, monkeypatch):
    hub, _ = hub_env
    monkeypatch.setattr(web, "KEEP_ALIVE_SECONDS", 0.5)
    conn = http.client.HTTPConnection("127.0.0.1", hub.ui.httpd.server_address[1], timeout=10)
    try:
        assert _get(conn)[0] == 200
        start = time.monotonic()
        assert conn.sock.recv(1) == b""
        assert time.monotonic() - start < 5
    finally:
        conn.close()


@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                    reason="optional browser verification")
def test_a_page_load_takes_a_handful_of_connections(hub_env):
    """In a real browser: the Servers page, with nothing kept from before, opens on a few connections, not one per
    file (about 35). Counted: the connections that carried a request. When connecting is slow, a browser opens
    spare ones that never carry any, and those aren't what keep-alive saves (#545)."""
    hub, client = hub_env
    handler = hub.ui.handler_class
    used = set()
    parse = handler.parse_request

    def counted(self):
        used.add(self.client_address)
        return parse(self)
    handler.parse_request = counted
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_page_connections.cjs")), client.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    files = int(result.stdout.strip().splitlines()[-1])
    assert files >= 30, result.stdout  # (what the page asked for)
    # (how many a browser opens at once depends on how busy the computer is: 14 were seen on GitHub's; without
    # keep-alive it's one for each)
    assert len(used) <= files // 2, f"{len(used)} connections for {files} requests"
