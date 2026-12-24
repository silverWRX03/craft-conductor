"""#610: a mod that was removed, or moved to Players, is off the server at the next start, also with Auto-update off;
nothing else is updated with it."""

import textwrap

import pytest

from craft_conductor import config as configmod, lock as lockmod

import conftest
from test_hub import login
from test_web import wait_for

# The fake server; it doesn't start while the mod's file named in blame.txt is there (then: what it prints).
BLAMED = textwrap.dedent("""\
    import pathlib, sys
    b = pathlib.Path("blame.txt")
    if b.exists():
        jar, words = b.read_text().split("|", 1)
        if (pathlib.Path("mods") / jar).exists():
            print("[main/ERROR]: " + words, flush=True)
            print(f"\\tat com.example.Bad.init(Bad.java:1) [{jar}:?]", flush=True)
            sys.exit(1)
""") + conftest.FAKE_SERVER
BUG, PLAYERS_ONLY = "mod failed to load", "java.lang.NoClassDefFoundError: net/minecraft/client/gui/screens/Screen"


@pytest.fixture
def server(hub_env, modrinth):
    """A stopped server with Auto-update off. Bad Mod needs Its Library and Shared Library; Good Mod needs Shared
    Library too, and its newer build, which waits for the owner, doesn't."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    (d.m.server_dir / "fake_server.py").write_text(BLAMED)
    for pid, slug, name, deps in (("ITSLIBRA", "itslib", "Its Library", []), ("SHAREDLI", "sharedlib", "Shared Library", []),
                                  ("GOODGOOD", "good", "Good Mod", ["SHAREDLI"]), ("OPTIONAL", "extra", "Extra", []),
                                  ("BADBADBA", "badmod", "Bad Mod", ["SHAREDLI", "ITSLIBRA"])):
        modrinth.project(pid, slug, name)
        modrinth.version(pid, "1.0", ["1.21.1"], filename=f"{slug}-1.0.jar", deps=deps)
    s = Server(d, c)
    for slug in ("badmod", "good", "extra"):
        assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": slug})[0] == 200
    configmod.set_mod_required(d.m.config.path, "modrinth", "extra", False)
    d.m.reload_config()
    assert c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    assert s.start()["state"] == "running"
    d.stop_server()
    assert s.jars() == {"badmod-1.0.jar", "itslib-1.0.jar", "sharedlib-1.0.jar", "good-1.0.jar", "extra-1.0.jar"}
    assert c.post("/api/servers/alpha/settings", {"auto_upgrade": False})[0] == 200
    modrinth.version("GOODGOOD", "1.1", ["1.21.1"], filename="good-1.1.jar")
    modrinth.version("SHAREDLI", "1.1", ["1.21.1"], filename="sharedlib-1.1.jar")
    return s


class Server:
    def __init__(self, d, c):
        self.d, self.c = d, c

    def start(self) -> dict:
        """Press Start; how it went: the status once it runs, or once it didn't."""
        status = lambda: self.c.get("/api/servers/alpha/status")[1]  # noqa: E731
        wait_for(lambda: status()["job"] is None, timeout=30)
        self.d.last_job = None
        assert self.c.post("/api/servers/alpha/server/start", {})[0] == 200
        wait_for(lambda: self.d.last_job is not None and status()["job"] is None, timeout=60)
        return status()

    def jars(self) -> set[str]:
        return {p.name for p in (self.d.m.server_dir / "mods").glob("*.jar")} - {"FAPI-0.1.jar"}


REST = {"sharedlib-1.0.jar", "good-1.0.jar", "extra-1.0.jar"}  # (at the builds they had)


@pytest.mark.parametrize("how", ["remove", "players"])
def test_the_next_start_runs_without_it(server, how):
    s, m = server, server.d.m
    (m.server_dir / "blame.txt").write_text("badmod-1.0.jar|" + (BUG if how == "remove" else PLAYERS_ONLY))
    p = s.start()["problem"]
    if how == "remove":
        action = next(a for a in p["actions"] if a["kind"] == "remove-mod")
        assert s.c.post("/api/servers/alpha/problem/fix", {"kind": "remove-mod", "filename": action["filename"]})[0] == 200
    else:  # (by itself, #585)
        assert "Start again to play without it" in p["fixed"], p
    now = s.start()
    assert now["state"] == "running" and now["problem"] is None, now
    assert s.jars() == REST  # (its own library goes with it; the shared one stays)
    lib = next(x for x in m.lock.mods if x.name == "Shared Library")
    assert lib.dependency_of == "modrinth:GOODGOOD"  # (Manage Mods shows it under the one that needs it now)
    s.d.stop_server()
    assert s.start()["state"] == "running" and s.jars() == REST


def test_a_mod_that_is_still_listed_stays(server, http):
    """One that can't be found on its site any more isn't one that was removed."""
    for key in [k for k in http.json if "OPTIONAL" in k or "/extra" in k]:
        del http.json[key]
    http.json[f"{conftest.MODRINTH}/projects"] = [p for p in http.json[f"{conftest.MODRINTH}/projects"] if p["id"] != "OPTIONAL"]
    assert server.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert server.start()["state"] == "running" and server.jars() == REST


def test_the_mod_sites_are_only_asked_when_a_mod_goes(server, monkeypatch):
    asked = []
    check = server.d.m.check
    monkeypatch.setattr(server.d.m, "check", lambda *a, **kw: asked.append(a) or check(*a, **kw))
    assert server.start()["state"] == "running" and not asked
    server.d.stop_server()

    def offline(*a, **kw):
        raise OSError("no internet")
    monkeypatch.setattr(server.d.m, "check", offline)  # (then it starts as it is, as when an update can't be looked for)
    before = server.jars()
    assert server.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert server.start()["state"] == "running" and server.jars() == before


def test_it_comes_back_when_the_server_does_not_start_without_it(server, monkeypatch):
    """As for an update: what doesn't start is undone, and isn't tried again at each start."""
    before = server.jars()
    (server.d.m.server_dir / "fake_server.py").write_text(
        "import pathlib, sys\nif not (pathlib.Path('mods') / 'badmod-1.0.jar').exists(): sys.exit('it is needed')\n" + conftest.FAKE_SERVER)
    assert server.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert server.start()["state"] == "running" and server.jars() == before
    tried = []
    apply = server.d.m.apply
    monkeypatch.setattr(server.d.m, "apply", lambda plan, *a, **kw: tried.append(plan) or apply(plan, *a, **kw))
    server.d.stop_server()
    assert server.start()["state"] == "running" and server.jars() == before and not tried
    server.d.stop_server()  # (another one is taken off: that's a new try)
    assert server.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "extra"})[0] == 200
    assert server.start()["state"] == "running" and server.jars() == before and len(tried) == 1


def test_nothing_comes_in_when_a_mod_is_only_removed(server, modrinth):
    """Good Mod's newer build waits for the owner, and so does the library only that one needs."""
    modrinth.project("NEWLIBBB", "newlib", "New Library")
    modrinth.version("NEWLIBBB", "1.0", ["1.21.1"], filename="newlib-1.0.jar")
    modrinth.version("GOODGOOD", "1.2", ["1.21.1"], filename="good-1.2.jar", deps=["NEWLIBBB"])
    s = server
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == REST
    s.d.stop_server()
    # (a mod that's added brings what it needs itself, and still not that library)
    modrinth.project("ITSOWNLI", "ownlib", "Own Library")
    modrinth.version("ITSOWNLI", "1.0", ["1.21.1"], filename="ownlib-1.0.jar")
    modrinth.project("ADDEDADD", "added", "Added Mod")
    modrinth.version("ADDEDADD", "1.0", ["1.21.1"], filename="added-1.0.jar", deps=["ITSOWNLI"])
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "added"})[0] == 200
    s.d.add_missing = True
    assert s.start()["state"] == "running" and s.jars() == REST | {"added-1.0.jar", "ownlib-1.0.jar"}


def test_a_library_taken_off_the_list_stays_while_an_installed_mod_needs_it(server, monkeypatch):
    """Good Mod 1.0 needs Shared Library; its newer build, which waits, doesn't."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200  # (needs it as well)
    assert s.start()["state"] == "running" and s.jars() == REST
    s.d.stop_server()
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "sharedlib"})[0] == 200
    lib = next(x for x in m.lock.mods if x.name == "Shared Library")
    lib.dependency_of = None  # (listed by itself, as after an update)
    lockmod.save(m.config.root, m.lock)
    tried = []
    apply = m.apply
    monkeypatch.setattr(m, "apply", lambda plan, *a, **kw: tried.append(plan) or apply(plan, *a, **kw))
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "sharedlib"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == REST and not tried
    s.d.stop_server()  # (once nothing needs it any more, it goes too)
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "good"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == {"extra-1.0.jar"}


def test_a_library_moved_to_players_goes_whatever_needs_it(server):
    s, m = server, server.d.m
    lib = next(x for x in m.lock.mods if x.name == "Shared Library")
    assert s.c.post("/api/servers/alpha/mods/players", {"key": lib.key, "on": True})[0] == 200
    assert lib.key in {x.key for x in m.unlisted_mods()}


@pytest.mark.parametrize("library, goes, stays, question", [
    ("sharedlib", ["badmod", "good"], {"extra-1.0.jar"},
     "Shared Library is needed by Bad Mod, Good Mod, so removing it removes those mods too. Continue?"),
    ("itslib", ["badmod"], REST, "Its Library is needed by Bad Mod, so removing it removes that mod too. Continue?"),
])
def test_a_library_takes_the_mods_that_need_it_only_when_told_to(server, library, goes, stays, question):
    """Remove, on the Dashboard, for a library that other picked mods need (#622): it's asked first."""
    s, m = server, server.d.m

    def picked():
        return sorted(x.id for x in m.config.mods if x.id != "fabric-api")
    before = picked()
    (m.server_dir / "blame.txt").write_text(f"{library}-1.0.jar|{BUG}")
    p = s.start()["problem"]
    press = {"kind": "remove-mod", "filename": f"{library}-1.0.jar"}
    assert press.items() <= next(a for a in p["actions"] if a["kind"] == "remove-mod").items()
    for extra in ({}, {"with_needers": "yes"}):
        status, body, _ = s.c.post("/api/servers/alpha/problem/fix", {**press, **extra})
        assert (status, body["error"], body["confirm"]) == (409, question, "needed-by")
        assert picked() == before and s.d.problem["actions"] == p["actions"]  # (nothing is done, and it can be pressed again)
    assert s.c.post("/api/servers/alpha/problem/fix", {**press, "with_needers": True})[0] == 200
    assert picked() == sorted(set(before) - set(goes))
    assert s.start()["state"] == "running" and s.jars() == stays
