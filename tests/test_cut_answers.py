"""A mod site whose answer is cut off, or that stands still: plain words, no web address, and a check that failed is a
failed job (#790)."""

import http.server
import io
import logging
import socketserver
import threading
import types
import urllib.error

import pytest

from craft_conductor import cli
from craft_conductor.http import HttpClient, HttpError

from test_hub import login
from test_web import wait_for

COULDNT = "couldn't reach 127.0.0.1; check your internet connection and try again"
TOO_LONG = "127.0.0.1 took too long to answer; check your internet connection and try again"
KINDS = {"stands still": TOO_LONG, "stands still halfway": TOO_LONG, "cut off": COULDNT, "cut off, no length": COULDNT,
         "not an answer": COULDNT, "a page to sign in": COULDNT}


@pytest.fixture
def site():
    """A site on this computer: /<kind> does what's wrong, /later/<kind> only the first time."""
    over, asked = threading.Event(), []

    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            asked.append(self.path)
            how = self.path.rsplit("/", 1)[-1].replace("%20", " ").replace("%2C", ",")
            body = b'{"a": "' + b"x" * 500 + b'"}'
            if self.path.startswith("/later/") and asked.count(self.path) > 1:
                how = ""
            if how == "stands still":
                over.wait(20)
                return
            if how == "not an answer":
                self.wfile.write(b"no\r\n\r\n")
                return
            if how == "a page to sign in":
                body = b"<html>Sign in to this network</html>"
            self.send_response(200)
            if how != "cut off, no length":
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body[:200] if how in KINDS and body[:1] == b"{" else body)
            self.wfile.flush()
            if how == "stands still halfway":
                over.wait(20)
        do_POST = do_GET

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Site)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield lambda path: f"{base}/{path.replace(' ', '%20').replace(',', '%2C')}"
    over.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("craft_conductor.http.time.sleep", lambda s: None)
    return HttpClient(retries=2, timeout=1, cache_ttl=0)


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_of_broken_answer_is_said_in_plain_words(site, client, kind):
    for ask in (client.get_json, lambda url: client.post_json(url, {"a": 1})):
        with pytest.raises(HttpError) as e:
            ask(site(kind))
        assert e.value.friendly == KINDS[kind] and e.value.url == site(kind) and e.value.status is None
    if "halfway" in kind or kind == "not an answer":  # (a text that ends early can't be told from a short one)
        with pytest.raises(HttpError) as e:
            client.get_text(site(kind))
        assert e.value.friendly == KINDS[kind]
    assert client.get_json(site(f"later/{kind}")) == {"a": "x" * 500}  # (asked again: it was only for a moment)


@pytest.fixture
def server(hub_env, http, client):
    """A server with a mod to add. ``breaks(kind, what)``: from then on the mod site's answers, or its downloads, are that."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "goodmod"})[0] == 200
    wait_for(lambda: not d.job, 30)

    def breaks(url, what):
        real = getattr(http, what)

        def ask(u, *a, **k):
            if "modrinth" not in u:
                return real(u, *a, **k)
            return client.download(url, *a, **k) if what == "download" else client.get_json(url)
        setattr(http, what, ask)
    return hub, c, breaks


def press(c, d, path, body=None):
    d.last_job = None
    assert c.post(path, body or {})[0] == 200
    wait_for(lambda: d.last_job is not None and not d.job, 60)
    message, _, report = d.last_job["message"].partition("\nThe details are in ")
    return d.last_job["ok"], message, report


@pytest.mark.parametrize("kind", ["stands still", "cut off", "cut off, no length"])
def test_a_check_that_failed_is_a_failed_job(server, site, kind):
    hub, c, breaks = server
    d, sent = hub.get("alpha"), []
    d.m.notifier.send = sent.append
    breaks(site(kind), "get_json")
    for path in ("updates/check", "updates/apply"):
        ok, message, report = press(c, d, f"/api/servers/alpha/{path}")
        assert (ok, message) == (False, KINDS[kind])
        with open(report, encoding="utf-8") as f:
            assert site(kind) in f.read()  # (all of it, for whoever helps)
    # By itself it's looked at again later: nothing more is said than before.
    seen = len(list((d.m.config.state_dir / "logs").glob("*.txt")))
    assert d.check_for_updates() == f"update check failed: {KINDS[kind]}"
    # A start goes on with the version that's there.
    ok, message, _ = press(c, d, "/api/servers/alpha/server/start")
    assert (ok, message, d.state) == (True, "started", "running")
    d.stop_server()
    assert sent == ["Server is up (Minecraft 1.21.1)"] and len(list((d.m.config.state_dir / "logs").glob("*.txt"))) == seen
    assert not any("http://" in e["message"] for e in c.get("/api/servers/alpha/events")[1]["events"])


@pytest.mark.parametrize("kind", ["stands still", "cut off", "not an answer", "a page to sign in"])
@pytest.mark.parametrize("what", ["get_json", "download"])
@pytest.mark.parametrize("job", ["update", "setup"])
def test_no_web_address_during_an_update_or_a_setup(server, site, job, what, kind):
    hub, c, breaks = server
    breaks(site(kind), what)
    if job == "update":
        ok, message, report = press(c, hub.get("alpha"), "/api/servers/alpha/updates/apply")
    else:
        ok, message, report = press(c, hub.get("main"), "/api/servers/main/setup", {
            "loader": "fabric", "minecraft": "1.21.1", "mods": ["goodmod"], "accept_eula": True})
    assert not ok and "http://" not in message and "Read(" not in message, message
    words = "the download from 127.0.0.1 was cut off before it was complete, so it wasn't used; try again" \
        if (what, kind) == ("download", "cut off") else KINDS[kind]
    if (what, kind) == ("download", "a page to sign in"):  # (a whole answer, only not the file)
        words = message[message.index("sha1 mismatch for a page to sign in: expected "):]
    assert message.endswith(words) and (what == "get_json" or message.startswith("could not prepare update (")), message
    with open(report, encoding="utf-8") as f:
        assert site(kind) in f.read()


CAUSE = "request failed: <urlopen error [Errno 11001] getaddrinfo failed>"


@pytest.fixture
def log_file(monkeypatch):
    """What the app itself writes in its log file, as `craft-conductor` sets it up."""
    out, root = io.StringIO(), logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "level", root.level)
    monkeypatch.setattr("sys.stderr", out)
    monkeypatch.setattr(cli, "_notice_ok", lambda args: True)
    assert cli._main(types.SimpleNamespace(verbose=False, root=cli.Path("."), fn=lambda args: 0)) == 0
    return out


@pytest.fixture
def offline(hub_env, http, monkeypatch):
    """A server with a mod that waits to go in. ``offline()``: from then on nothing on the internet answers."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "goodmod"})[0] == 200
    wait_for(lambda: not d.job, 30)

    def gone(url, *a, **k):
        raise HttpError(url, None, CAUSE) from urllib.error.URLError("getaddrinfo failed")

    def off(*what):
        for name in what or ("get_json", "get_text", "download", "post_json"):
            monkeypatch.setattr(http, name, gone)
    return hub, c, d, off


def activity(c):
    return [e["message"] for e in c.get("/api/servers/alpha/events")[1]["events"]]


def test_no_page_shows_a_web_address_without_internet(offline, log_file):
    hub, c, _, off = offline
    off()
    couldnt = "couldn't reach {}; check your internet connection and try again"
    mojang, modrinth = couldnt.format("piston-meta.mojang.com"), couldnt.format("api.modrinth.com")
    status, page = c.get("/api/hub/setup")[:2]
    assert (status, page["versions_error"]) == (200, f"couldn't load the list of Minecraft versions: {mojang}")
    for path, says in (("/api/hub/setup/newest?loader=fabric", f"couldn't load the list of Minecraft versions: {mojang}"),
                       ("/api/servers/alpha/beta", f"couldn't load Minecraft's beta versions: {mojang}"),
                       ("/api/hub/modpack/preview?version=ABCD1234", modrinth)):
        log_file.truncate(0)
        assert c.get(path)[:2] == (502, {"error": says}), path
        assert CAUSE in log_file.getvalue(), path  # (nothing else says it)
    log_file.truncate(0)
    assert hub.check_self_update() == "couldn't check for Craft Conductor updates: " + couldnt.format("api.github.com")
    assert CAUSE in log_file.getvalue()
    assert not [x for x in activity(c) if "http" in x]


def test_a_mod_that_cant_be_compared_with_the_other_site(http):
    from craft_conductor.mods import ModError
    from craft_conductor.mods.base import Project
    from craft_conductor.mods.curseforge import CurseForgeProvider
    from craft_conductor.mods.modrinth import ModrinthProvider

    def gone(url, *a, **k):
        raise HttpError(url, None, CAUSE)
    http.get_json = gone
    for provider in (ModrinthProvider(http), CurseForgeProvider(http, "key")):
        with pytest.raises(ModError) as e:
            provider.find_same(Project("other", "1", "a-mod", "A Mod"))
        assert "couldn't reach api." in str(e.value) and "http" not in str(e.value), e.value


@pytest.mark.parametrize("what", ["get_json", "download"])
def test_the_log_file_has_the_cause_and_activity_doesnt(offline, log_file, what):
    """The automatic check, and a start with an update waiting: neither writes a failure report."""
    hub, c, d, off = offline
    off(what)
    if what == "get_json":
        assert d.check_for_updates().startswith("update check failed: couldn't reach ")
        assert CAUSE in log_file.getvalue() and "(https://" in log_file.getvalue()
        log_file.truncate(0)
    ok, message, _ = press(c, d, "/api/servers/alpha/server/start")
    d.stop_server()
    assert (ok, message) == (True, "started") if what == "get_json" else ok
    assert CAUSE in log_file.getvalue() and "(https://" in log_file.getvalue(), log_file.getvalue()
    said = activity(c)
    assert [x for x in said if "couldn't reach " in x] and not [x for x in said if "http" in x or "urlopen" in x], said


def test_an_update_undone_over_a_site_has_the_cause_in_its_report(offline, monkeypatch):
    """Its Minecraft needs a Java that can't be downloaded, say."""
    hub, c, d, off = offline
    real, tried = d.m.start_server, []

    def start(*a, **k):
        tried.append(1)
        if len(tried) == 1:
            raise HttpError("https://api.adoptium.net/v3/assets", None, CAUSE)
        return real(*a, **k)
    monkeypatch.setattr(d.m, "start_server", start)
    ok, message, report = press(c, d, "/api/servers/alpha/updates/apply")
    assert not ok and "couldn't reach api.adoptium.net" in message and "http" not in message, message
    with open(report, encoding="utf-8") as f:
        assert f"{CAUSE} (https://api.adoptium.net/v3/assets)" in f.read()
