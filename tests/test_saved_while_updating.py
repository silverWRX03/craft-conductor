"""While an update can still put the server's folder back as it was, nothing is saved in that folder (it would be gone
again if the update fails): the page says that the server is being updated. What's kept elsewhere is saved as ever (#747)."""

import base64
import threading

import pytest

from craft_conductor import backup, config as configmod, hub as hubmod, snapshots
from craft_conductor.properties import read_properties, write_properties

from test_hub import login
from test_manager import manager
from test_server_icon import png
from test_web import wait_for

BASE = "/api/servers/alpha"
UPDATING = "The server is being updated. Try again when that's done."


@pytest.fixture
def alpha(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    server = d.m.server_dir
    write_properties(server / "server.properties", {"white-list": "false", "view-distance": "10"})
    (server / "config").mkdir(exist_ok=True)
    (server / "config" / "good.toml").write_text("a = 1\n")
    (server / "mods").mkdir(exist_ok=True)
    (server / "mods" / "mine.jar").write_bytes(b"PK mine")
    for name in ("whitelist.json", "ops.json", "banned-players.json"):
        (server / name).write_text("[]")
    modrinth.project("NEW", "newmod", "New Mod")
    return d, c


def in_the_folder(c):
    """Each thing the page saves in the server's folder: (its name, saves it)."""
    post = lambda path, body: lambda: c.post(BASE + path, body)[:2]  # noqa: E731
    return [
        ("whitelist", post("/settings", {"properties": {"white-list": "true"}})),
        ("port", post("/settings", {"port": 25790})),
        ("both kinds", post("/settings", {"properties": {"view-distance": "6"}, "memory": "3G"})),
        ("config file", post("/configs/file", {"path": "config/good.toml", "text": "a = 2\n"})),
        ("icon", post("/server-icon", {"png": base64.b64encode(png()).decode()})),
        ("no icon", post("/server-icon/remove", {})),
        ("mod file off", post("/mods/jar", {"name": "mine.jar", "action": "disable"})),
        ("mod file to players", post("/mods/jar/to-players", {"name": "mine.jar"})),
        ("own mod file", lambda: c.call("POST", BASE + "/mods/local?filename=other.jar", raw=b"PK other")[:2]),
        ("ban", post("/players/action", {"action": "ban", "name": "Steve"})),
        ("let in", post("/join-requests/answer", {"name": "Alex", "allow": True})),
    ]


def saved(d) -> dict:
    server = d.m.server_dir
    return {str(p.relative_to(server)): p.read_bytes() for p in [
        *server.glob("*.json"), *server.glob("*.png"), server / "server.properties", *(server / "config").glob("*"),
        *(server / "mods").glob("mine*"), *(server / "mods").glob("other*")]}


@pytest.mark.parametrize("fails", [True, False])
@pytest.mark.parametrize("at", ["backup", "start"])
def test_what_would_be_undone_isnt_saved(alpha, modrinth, monkeypatch, at, fails):
    d, c = alpha
    modrinth.version("NEW", "1.0", ["1.21.1"], filename=("crash-" if fails else "") + "NEW-1.0.jar")
    assert c.post(f"{BASE}/mods/add", {"source": "modrinth", "id": "newmod"})[0] == 200
    there, go = threading.Event(), threading.Event()

    def held(real):
        def fn(*a, **k):
            there.set()
            assert go.wait(60)
            return real(*a, **k)
        return fn
    if at == "backup":
        monkeypatch.setattr(backup, "create", held(backup.create))
    else:
        monkeypatch.setattr(d.m, "start_server", held(d.m.start_server))
    before = saved(d)
    assert c.post(f"{BASE}/updates/apply", {})[0] == 200
    try:
        assert there.wait(40), d.last_job
        memory = d.m.config.server.memory
        for name, save in in_the_folder(c):
            status, r = save()
            assert (status, r.get("error")) == (409, UPDATING), (name, status, r)
        assert d.m.config.server.memory == memory != "3G"  # (nor the half of it that would stay)
        assert saved(d) == before
        # (what isn't in the server's folder is saved, also when the page sends the other settings along as they are)
        assert c.post(f"{BASE}/settings", {"properties": {"view-distance": "10"}, "memory": "2G"})[0] == 200
        assert c.post(f"{BASE}/join-requests/answer", {"name": "Alex", "allow": False})[0] == 200
    finally:
        go.set()
    assert wait_for(lambda: d.job is None and d.last_job, 60)
    assert ("rolled back" in d.last_job["message"]) == fails, d.last_job
    assert configmod.load(d.m.config.root).server.memory == "2G"
    for name, save in in_the_folder(c):
        if name not in ("mod file to players", "ban", "let in"):
            assert save()[0] == 200, name
    assert read_properties(d.m.server_dir / "server.properties")["view-distance"] == "6"


def test_an_update_that_couldnt_be_undone_yet(alpha):
    d, c = alpha
    d.m.config.state_dir.mkdir(parents=True, exist_ok=True)
    d.m.journal_path.write_text("{}")  # (putting its backup back failed: the next start does it)
    for name, save in in_the_folder(c):
        status, r = save()
        assert status == 409 and r["error"] == "The last update still has to be undone. Start the server first, then try again.", (name, r)
    d.m.journal_path.unlink()
    assert c.post(f"{BASE}/settings", {"properties": {"white-list": "true"}})[0] == 200


def test_start_undoes_the_update_before_it_refuses_the_port(alpha, hub_env, modrinth, monkeypatch):
    """Start said to give the server another port in its Settings, and Settings to start the server first."""
    d, c = alpha
    hub, _ = hub_env
    modrinth.version("NEW", "1.0", ["1.21.1"], filename="crash-NEW-1.0.jar")
    assert c.post(f"{BASE}/mods/add", {"source": "modrinth", "id": "newmod"})[0] == 200
    with monkeypatch.context() as m:
        m.setattr(snapshots, "undo_update", lambda *a, **k: (_ for _ in ()).throw(OSError(13, "Permission denied")))
        assert c.post(f"{BASE}/updates/apply", {})[0] == 200
        assert wait_for(lambda: d.job is None and d.last_job, 60) and d.m.journal_path.exists(), d.last_job
    port = read_properties(d.m.server_dir / "server.properties").get("server-port", "25565")
    other, runs = hub.get("main"), hubmod._runs
    other.m.server_dir.mkdir(parents=True, exist_ok=True)
    write_properties(other.m.server_dir / "server.properties", {"server-port": port})
    monkeypatch.setattr(hubmod, "_runs", lambda x: x is other or runs(x))
    d.last_job = None
    assert c.post(f"{BASE}/server/start")[0] == 200
    assert wait_for(lambda: d.job is None and d.last_job, 60) and "give this server another port in its Settings" in d.last_job["message"], d.last_job
    assert not d.m.journal_path.exists() and not list(d.m.mods_dir.glob("crash-*"))
    assert c.post(f"{BASE}/settings", {"port": 25790})[0] == 200
    assert read_properties(d.m.server_dir / "server.properties")["server-port"] == "25790"


def test_a_backup_that_cant_be_made_leaves_nothing_shut(alpha, modrinth, monkeypatch):
    d, c = alpha
    modrinth.version("NEW", "1.0", ["1.21.1"])
    assert c.post(f"{BASE}/mods/add", {"source": "modrinth", "id": "newmod"})[0] == 200

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(backup, "create", full)
    assert c.post(f"{BASE}/updates/apply", {})[0] == 200
    assert wait_for(lambda: d.job is None and d.last_job, 60) and "couldn't be made" in d.last_job["message"], d.last_job
    assert not d.m.may_go_back()
    assert c.post(f"{BASE}/settings", {"properties": {"white-list": "true"}})[0] == 200
