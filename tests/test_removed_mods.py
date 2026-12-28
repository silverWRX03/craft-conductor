"""#610: a mod that was removed, or moved to Players, is off the server at the next start, also with Auto-update off;
nothing else is updated with it."""

import io
import json
import textwrap
import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import backup, config as configmod, daemon, explain, lock as lockmod, snapshots

import conftest
from test_hub import login
from test_right_reason import REFUSED, _with_class
from test_web import wait_for

# The fake server; it doesn't start while a mod's file named in blame.txt is there (then: what it prints), nor without one
# named there with a "!". (No name: whatever is there.)
BLAMED = textwrap.dedent("""\
    import pathlib, sys
    b = pathlib.Path("blame.txt")
    for line in b.read_text().splitlines() if b.exists() else []:
        jar, words = line.split("|", 1)
        if (pathlib.Path("mods") / jar.lstrip("!")).exists() != jar.startswith("!"):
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
        modrinth.version(pid, "1.0", ["1.21.1"], filename=f"{slug}-1.0.jar", deps=deps, content=_fabric(slug))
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

    def blame(self, *lines: str) -> None:
        (self.d.m.server_dir / "blame.txt").write_text("\n".join(lines))

    def press_remove(self, problem: dict, name: str) -> str:
        """Press Remove for a mod under "What went wrong" on the Dashboard."""
        action = next(a for a in problem["actions"] if a["kind"] == "remove-mod" and a["name"] == name)
        status, body, _ = self.c.post("/api/servers/alpha/problem/fix", {"kind": "remove-mod", "filename": action["filename"]})
        assert status == 200, body
        return body["message"]

    def jars(self) -> set[str]:
        return {p.name for p in (self.d.m.server_dir / "mods").glob("*.jar")} - {"FAPI-0.1.jar"}


def offline(*a, **kw):
    raise OSError("no internet")


def _fabric(mod_id: str, *needs: str) -> bytes:
    """A mod's file that says what it needs."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": mod_id, "version": "1.0", "depends": dict.fromkeys(needs, "*")}))
    return b.getvalue()


AUTO = pytest.mark.parametrize("auto", [False, True], ids=["auto-off", "auto-on"])
REST = {"sharedlib-1.0.jar", "good-1.0.jar", "extra-1.0.jar"}  # (at the builds they had)


@pytest.mark.parametrize("how", ["remove", "players"])
def test_the_next_start_runs_without_it(server, how):
    s, m = server, server.d.m
    (m.server_dir / "blame.txt").write_text("badmod-1.0.jar|" + (BUG if how == "remove" else PLAYERS_ONLY))
    p = s.start()["problem"]
    kind = "remove-mod" if how == "remove" else "players-only"  # (the button "Move to players' mods")
    action = next(a for a in p["actions"] if a["kind"] == kind)
    assert s.c.post("/api/servers/alpha/problem/fix", {"kind": kind, "filename": action["filename"]})[0] == 200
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


@AUTO
@pytest.mark.parametrize("noted", ["as it is", "Craft Conductor opened again", "by an older version"])
def test_two_mods_that_stop_the_server(server, http, noted, auto):
    """Each is taken off for good: without the first, the server didn't start either, and that one was put back (#650)."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    s.blame(f"badmod-1.0.jar|{BUG}", f"extra-1.0.jar|{BUG}")
    p = s.start()["problem"]
    if noted == "by an older version":  # (it didn't note that a start failed)
        m.lock.didnt_start = []
        lockmod.save(m.config.root, m.lock)
    elif noted == "Craft Conductor opened again":
        m.lock = lockmod.load(m.config.root)
    before = backup.list_backups(m.config.backups.dir)
    s.press_remove(p, "Bad Mod")
    now = s.start()
    if noted == "by an older version":  # (so it was tried, and undone, as an update: Remove again says that it may go)
        assert "badmod-1.0.jar" in s.jars()
        assert s.press_remove(now["problem"], "Bad Mod") == "Bad Mod is off the list already: it's gone at the next start"
        now = s.start()
    p = now["problem"]
    assert now["state"] == "stopped" and s.jars().isdisjoint({"badmod-1.0.jar", "itslib-1.0.jar"}), now
    assert p["title"] == "Extra stopped the server" and (auto or "update" not in p), p  # (auto-on: Good Mod's update failed over it too)
    archive = next(x for x in backup.list_backups(m.config.backups.dir) if x not in before)  # (the way back)
    s.press_remove(p, "Extra")
    now = s.start()
    assert now["state"] == "running" and now["problem"] is None and m.lock.didnt_start == []
    assert {x.split("-")[0] for x in s.jars()} == {"good", *([] if auto else ["sharedlib"])}
    s.d.stop_server()
    snapshots.roll_back(archive, m)
    assert {"badmod-1.0.jar", "itslib-1.0.jar", "extra-1.0.jar"} <= s.jars()


@pytest.mark.parametrize("blamed", [
    "good-1.0.jar|**** FAILED TO BIND TO PORT!", "good-1.0.jar|java.lang.OutOfMemoryError: Java heap space",
    "|There is insufficient memory for the Java Runtime Environment to continue.",
    "|java.io.IOException: There is not enough space on the disk",
    "|net.minecraft.util.DirectoryLock$LockException: session.lock: already locked (possibly by other Minecraft instance?)",
    "|"], ids=["port", "heap", "memory", "disk", "world open", "not a word"])
def test_a_failed_start_that_is_no_mods_fault_changes_nothing(server, blamed):
    """The mods work: one the server needs comes back, as after any start that worked."""
    s, m = server, server.d.m
    before = s.jars()
    s.blame(f"good-1.0.jar|{BUG}")  # (what an earlier start failed over doesn't count any more)
    assert s.start()["state"] == "stopped" and m.didnt_start()
    s.blame(blamed)
    assert s.start()["state"] == "stopped" and m.lock.didnt_start == []
    s.blame("!badmod-1.0.jar|it is needed")
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == before


@pytest.mark.parametrize("have", [["badmod"], ["badmod", "extra"]], ids=["one mod has it", "two have it"])
def test_a_class_for_a_newer_java(server, have):
    """Java's words name no mod. When only one has that class the start surely failed over it, and Remove is for good;
    when it may be either's, the one that's taken off comes back (#624, #650)."""
    s, m = server, server.d.m
    for x in have:
        _with_class(m.mods_dir / f"{x}-1.0.jar")
    (m.server_dir / "fake_server.py").write_text(
        f"import pathlib, sys\nif any(pathlib.Path('mods', x + '-1.0.jar').exists() for x in {have!r}): sys.exit({REFUSED!r})\n" + BLAMED)
    s.blame(f"extra-1.0.jar|{BUG}")
    p, sure = s.start()["problem"], len(have) == 1
    assert p["title"] == ("Bad Mod needs a newer Java" if sure else "A mod needs a newer Java") and m.didnt_start() == sure, p
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "stopped" and ("badmod-1.0.jar" in s.jars()) != sure


def test_another_file_of_yours_makes_it_another_start(server):
    """The mod file of the owner's own that stopped the server is gone: what's installed may well work now."""
    s, m = server, server.d.m
    (m.mods_dir / "Mine.jar").write_bytes(b"mine")
    s.blame(f"Mine.jar|{BUG}")
    assert s.start()["state"] == "stopped" and m.didnt_start()
    (m.mods_dir / "Mine.jar").unlink()
    before = s.jars()
    assert not m.didnt_start()
    s.blame("!badmod-1.0.jar|it is needed")
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == before


@AUTO
@pytest.mark.parametrize("ran", [True, False], ids=["it ran with it", "it didn't start with it"])
def test_another_mod_is_gone_from_its_site(server, http, modrinth, monkeypatch, ran, auto):
    """No update can be put together then: the mod that was removed goes all the same, and the others stay as they are."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    if not ran:
        s.blame(f"badmod-1.0.jar|{BUG}")
        assert s.start()["state"] == "stopped"
    for key in [k for k in http.json if "GOODGOOD" in k or k.endswith("/good")]:
        del http.json[key]
    http.json[f"{conftest.MODRINTH}/projects"] = [p for p in http.json[f"{conftest.MODRINTH}/projects"] if p["id"] != "GOODGOOD"]
    said = []
    monkeypatch.setattr(m.notifier, "send", said.append)
    (m.mods_dir / "extra-1.0.jar").write_bytes(b"the owner's own build of it")
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == REST
    assert (m.mods_dir / "extra-1.0.jar").read_bytes() == b"the owner's own build of it"
    assert not [x for x in said if "is out" in x], said  # ("Minecraft 1.21.1 is out; waiting on: good", on a server that runs it)


@pytest.mark.parametrize("ran", [True, False], ids=["it ran", "it didn't start"])
@pytest.mark.parametrize("how", ["added again", "both names in the list", "the list changed by hand"])
def test_a_mod_with_a_new_name_on_its_site_stays(server, modrinth, monkeypatch, how, ran):
    """The list has it by its new name, and the lock file by the old one: that they're the same, only its site can say."""
    s, m = server, server.d.m
    before = s.jars()
    if not ran:
        s.blame(f"good-1.0.jar|{BUG}")
        assert s.start()["state"] == "stopped"
        s.blame()
    modrinth.project("BADBADBA", "newname", "Bad Mod")
    modrinth.version("BADBADBA", "1.0", ["1.21.1"], filename="badmod-1.0.jar", deps=["SHAREDLI", "ITSLIBRA"])
    if how == "both names in the list":
        configmod.append_mod(m.config.path, configmod.ModSpec("modrinth", "newname"))
    if how == "the list changed by hand":
        configmod.remove_mod(m.config.path, "modrinth", "badmod")
        configmod.append_mod(m.config.path, configmod.ModSpec("modrinth", "newname"))
    else:
        assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    if how == "added again":
        assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "newname"})[0] == 200
    monkeypatch.setattr(m, "check", offline)
    assert s.start()["state"] == "running" and s.jars() == before


def test_what_may_be_listed_by_another_name_stays_without_the_mod_sites(server, monkeypatch):
    """A mod list with a mod's short name, and an installed mod from before that name was noted: only its site can say
    that they're the same, or that it isn't the mod that was removed."""
    s, m = server, server.d.m
    next(x for x in m.lock.mods if x.name == "Extra").listed_as = None
    lockmod.save(m.config.root, m.lock)
    m._found = {}  # (and Craft Conductor was opened again: no check has asked its site yet)
    before, check = s.jars(), m.check
    monkeypatch.setattr(m, "check", offline)
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == before
    s.d.stop_server()
    monkeypatch.setattr(m, "check", check)
    assert s.start()["state"] == "running" and s.jars() == REST


def test_removing_a_mod_again_that_is_off_the_list_already(server):
    s, m = server, server.d.m
    s.blame(f"badmod-1.0.jar|{BUG}")
    p = s.start()["problem"]
    s.press_remove(p, "Bad Mod")
    s.d.problem = p  # (the page still shows it)
    assert s.press_remove(p, "Bad Mod") == "Bad Mod is off the list already: it's gone at the next start"


def _press(s, status: dict, name: str) -> dict:
    s.press_remove(status["problem"], name)
    return s.start()


SAID = {  # what ends Minecraft, and how often Remove has to be pressed for each of the two mods
    "its mixin": ("Mixin apply for mod {0} failed\nException in thread \"main\" java.lang.RuntimeException: Mixin transformation of x failed\n"
                  "Caused by: org.spongepowered.asm.mixin.throwables.MixinApplyError: Mixin [{0}.mixins.json:WorldMixin from mod {0}] "
                  "from phase [DEFAULT] in config [{0}.mixins.json] FAILED during APPLY", "", 1),
    "only the crash report names it": ("Encountered an unexpected exception\njava.lang.NullPointerException: x\n"
                                       "\tat net.minecraft.class_1.a(class_1.java:3) ~[server-intermediary.jar:?]",
                                       "---- Minecraft Crash Report ----\nDescription: Exception in server tick loop\n\nSuspected Mods: {0} ({0})\n", 2)}


@AUTO
@pytest.mark.parametrize("how", SAID)
def test_remove_once_more_is_for_good(server, how, auto):
    """Two mods stop the server, and it isn't sure from every word which one did: the first comes back then, and goes for
    good when Remove is pressed on it again (#650)."""
    s, (words, report, times) = server, SAID[how]
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    (s.d.m.server_dir / "fake_server.py").write_text(textwrap.dedent(f"""\
        import pathlib, sys, time
        for mod in ("badmod", "extra"):
            if (pathlib.Path("mods") / (mod + "-1.0.jar")).exists():
                print("[Server thread/ERROR]: " + {words!r}.replace("{{0}}", mod), flush=True)
                if {report!r}:
                    reports = pathlib.Path("crash-reports")
                    reports.mkdir(exist_ok=True)
                    (reports / f"crash-{{time.time_ns()}}.txt").write_text({report!r}.replace("{{0}}", mod))
                sys.exit(1)
        """) + conftest.FAKE_SERVER)
    now = s.start()
    for name, jar in (("Bad Mod", "badmod-1.0.jar"), ("Extra", "extra-1.0.jar")):
        for n in range(times):
            assert jar in s.jars() and now["state"] == "stopped", (name, n, now)
            now = _press(s, now, name)
            if name == "Extra" and now["state"] == "running":  # (nothing else stops it: once is enough)
                break
        assert jar not in s.jars(), (name, now)
    assert now["state"] == "running" and now["problem"] is None


def test_remove_twice_in_a_row_is_still_tried_first(server):
    """Only a mod that was tried and put back goes for good: two presses before the next start are one."""
    s, m, key = server, server.d.m, "modrinth:BADBADBA"
    before = s.jars()
    s.blame("!badmod-1.0.jar|it is needed")
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert m.take_off_again(key) and not m.didnt_start()
    assert s.start()["state"] == "running" and s.jars() == before
    assert m.take_off_again(key) and m.didnt_start()  # (now it was)
    m.apply(m.without_unlisted(), server=s.d.proc, restart=True)  # (an update meanwhile doesn't leave a server off that runs)
    wait_for(lambda: s.c.get("/api/servers/alpha/status")[1]["state"] == "running", timeout=30)
    assert s.jars() == before
    s.d.stop_server()
    assert m.take_off_again(key)
    assert s.start()["state"] == "stopped" and "badmod-1.0.jar" not in s.jars()


@pytest.mark.parametrize("added", ["it stops the server too", "it's refused"])
def test_a_mod_added_after_remove(server, modrinth, added):
    """With Auto-update on. Another mod's name on the list doesn't keep the removed one there (#650)."""
    s = server
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    modrinth.project("ADDEDADD", "added", "Added Mod")
    modrinth.version("ADDEDADD", "1.0", ["1.21.1"], filename="added-1.0.jar",
                     content=_fabric("added", "nowhere") if added == "it's refused" else None)
    s.blame(f"badmod-1.0.jar|{BUG}", f"added-1.0.jar|{BUG}")
    s.press_remove(s.start()["problem"], "Bad Mod")
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "added"})[0] == 200
    now = s.start()
    if now["state"] != "running":
        now = _press(s, now, "Bad Mod")
    assert now["state"] == "running" and s.jars().isdisjoint({"badmod-1.0.jar", "added-1.0.jar"}), now


@pytest.mark.parametrize("then", ["Update", "look"])
def test_update_instead_of_start(server, modrinth, then):
    """The mod that stopped the server was removed, and there's nothing else to update: the server runs after it (#650)."""
    s = server
    for pid in ("GOODGOOD", "SHAREDLI"):  # (no newer builds of the others)
        modrinth.versions[pid].pop()
        modrinth._publish(pid)
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    s.blame(f"badmod-1.0.jar|{BUG}")
    s.press_remove(s.start()["problem"], "Bad Mod")
    if then == "Update":
        assert s.c.post("/api/servers/alpha/updates/apply", {})[0] == 200
        wait_for(lambda: s.c.get("/api/servers/alpha/status")[1]["job"] is None, timeout=60)
    else:  # (Start with the computer is on)
        s.d.autostart = True
        s.d.check_for_updates()
        s.d.autostart = False
    now = s.c.get("/api/servers/alpha/status")[1]
    assert now["state"] == "running" and now["problem"] is None and s.jars() == REST


def test_the_mod_sites_are_only_asked_when_a_mod_goes(server, monkeypatch):
    asked = []
    check = server.d.m.check
    monkeypatch.setattr(server.d.m, "check", lambda *a, **kw: asked.append(a) or check(*a, **kw))
    assert server.start()["state"] == "running" and not asked
    server.d.stop_server()
    monkeypatch.setattr(server.d.m, "check", offline)  # (what's to go is known without them, #650)
    server.d.m.lock.skipped = {"modrinth:PLAYERSS": "only players run it"}
    assert server.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert server.start()["state"] == "running" and server.jars() == REST
    assert server.d.m.lock.skipped == {"modrinth:PLAYERSS": "only players run it"}  # (what's known of the others stays too)


def test_a_mod_moved_to_players_goes_without_the_mod_sites_too(server, monkeypatch):
    """It's noted by the name it has in the list as well, as after a check."""
    s, m = server, server.d.m
    monkeypatch.setattr(m, "check", offline)
    assert s.c.post("/api/servers/alpha/mods/players", {"key": "modrinth:BADBADBA", "on": True})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == REST
    assert m.lock.client_only == {"modrinth:BADBADBA": "Bad Mod"} and m.lock.left_out_as == {"modrinth:BADBADBA": "modrinth:badmod"}


def test_it_stays_when_the_server_ran_with_it_only(server):
    """The server ran with Bad Mod and not without it. When it doesn't start at all later, that mod isn't what goes; and
    what's added then gets in."""
    s, m = server, server.d.m
    before = s.jars()
    s.blame("!badmod-1.0.jar|it is needed")
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == before
    s.d.stop_server()
    s.blame("!badmod-1.0.jar|it is needed", f"extra-1.0.jar|{BUG}")
    for _ in range(2):
        p = s.start()["problem"]
        assert p["title"] == "Extra stopped the server" and s.jars() == before
    s.press_remove(p, "Extra")
    assert s.start()["state"] == "running" and s.jars() == before - {"extra-1.0.jar"}
    s.d.stop_server()  # (that very mod is what stops it now: Remove takes it off)
    s.blame(f"badmod-1.0.jar|{BUG}")
    assert s.press_remove(s.start()["problem"], "Bad Mod") == "Bad Mod is off the list already: it's gone at the next start"
    assert s.start()["state"] == "running" and s.jars() == {"sharedlib-1.0.jar", "good-1.0.jar"}


@pytest.mark.parametrize("alone", [True, False], ids=["alone", "in one go with an update"])
@pytest.mark.parametrize("way", ["start", "update", "look", "roll back"])
def test_a_mod_the_server_needs_is_never_off_for_good(server, modrinth, way, alone):
    """However it's tried again once the server doesn't start over another mod."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    if alone:
        for pid in ("GOODGOOD", "SHAREDLI"):  # (no newer builds of the others)
            modrinth.versions[pid].pop()
            modrinth._publish(pid)
    before = s.jars()
    s.blame("!badmod-1.0.jar|it is needed")
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    assert s.start()["state"] == "running" and s.jars() == before
    s.d.stop_server()
    s.blame("!badmod-1.0.jar|it is needed", f"extra-1.0.jar|{BUG}")
    assert s.start()["state"] == "stopped" and m.didnt_start()
    if way == "roll back":  # (to the backup from before it was taken off)
        snapshots.roll_back(backup.list_backups(m.config.backups.dir)[-1], m)
        assert not m.didnt_start() and "modrinth:BADBADBA" in lockmod.load(m.config.root).needed
    if way == "update":
        assert s.c.post("/api/servers/alpha/updates/apply", {})[0] == 200
        wait_for(lambda: s.c.get("/api/servers/alpha/status")[1]["job"] is None, timeout=60)
    elif way == "look":
        assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "extra"})[0] == 200
        s.d.autostart = True
        try:
            s.d.check_for_updates()
        except RuntimeError as e:
            assert "rolled back" in str(e)
        s.d.autostart = False
    else:
        s.start()
    assert "badmod-1.0.jar" in s.jars()


def test_a_roll_back_brings_a_mod_back_to_stay(server):
    """It was off for good, as the server didn't start with it; the backup from before that says so too."""
    s, m = server, server.d.m
    before = s.jars()
    s.blame(f"badmod-1.0.jar|{BUG}")
    s.press_remove(s.start()["problem"], "Bad Mod")
    assert s.start()["state"] == "running" and "badmod-1.0.jar" not in s.jars()
    s.d.stop_server()
    snapshots.roll_back(backup.list_backups(m.config.backups.dir)[-1], m)
    s.blame("!badmod-1.0.jar|it is needed")
    assert s.start()["state"] == "running" and s.jars() == before


def test_a_copy_is_always_started(server):
    """Try it on a copy first, of a server that didn't start: that the copy does is what it's for."""
    s, m = server, server.d.m
    s.blame(f"badmod-1.0.jar|{BUG}")
    s.press_remove(s.start()["problem"], "Bad Mod")
    done = m.apply(m.without_unlisted(), restart=True, make_backup=False)  # (as rehearsal.py does)
    assert done.ok and done.process is not None and done.process.running
    done.process.stop(30)


@AUTO
@pytest.mark.parametrize("first", ["it was removed before", "both at once"])
def test_add_only_adds_beside_a_mod_the_server_needs(server, modrinth, first, auto):
    """Bad Mod was removed, and the server doesn't start without it: what's added gets in all the same (#610)."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    modrinth.project("ADDEDADD", "added", "Added Mod")
    modrinth.version("ADDEDADD", "1.0", ["1.21.1"], filename="added-1.0.jar")
    before = s.jars()
    s.blame("!badmod-1.0.jar|it is needed")
    assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "badmod"})[0] == 200
    if first == "both at once":
        assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "added"})[0] == 200
        s.d.add_missing = True
    assert s.start()["state"] == "running" and s.jars() == before
    s.d.stop_server()
    if first != "both at once":
        assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "added"})[0] == 200
    s.d.add_missing = True  # (Add on the Dashboard)
    assert s.start()["state"] == "running" and s.jars() == before | {"added-1.0.jar"}


@AUTO
@pytest.mark.parametrize("first", ["removed before", "both at once"])
def test_add_beside_a_mod_whose_removal_is_refused(server, modrinth, first, auto):
    """Another mod's own file asks for the removed one, so it isn't even tried without it: what's added gets in too (#610)."""
    s, m = server, server.d.m
    modrinth.project("NEEDEDNE", "needed", "Needed")
    modrinth.version("NEEDEDNE", "1.0", ["1.21.1"], filename="needed-1.0.jar", content=_fabric("needed"))
    modrinth.project("ASKINGAS", "asking", "Asking")
    modrinth.version("ASKINGAS", "1.0", ["1.21.1"], filename="asking-1.0.jar", content=_fabric("asking", "needed"))
    modrinth.project("ADDEDADD", "added", "Added Mod")
    modrinth.version("ADDEDADD", "1.0", ["1.21.1"], filename="added-1.0.jar", content=_fabric("added"))
    for slug in ("needed", "asking"):
        assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": slug})[0] == 200
    s.d.add_missing = True
    assert s.start()["state"] == "running" and {"needed-1.0.jar", "asking-1.0.jar"} <= s.jars()
    s.d.stop_server()
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    remove = lambda: s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "needed"})[0]  # noqa: E731
    if first == "removed before":
        assert remove() == 200
        assert s.start()["state"] == "running" and "needed-1.0.jar" in s.jars() and m.lock.needed == ["modrinth:NEEDEDNE"]
        s.d.stop_server()
    s.blame("!added-1.0.jar|it is needed")
    assert s.start()["state"] == "stopped"
    if first == "both at once":
        assert remove() == 200
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "added"})[0] == 200
    for _ in range(2 if first == "both at once" else 1):  # (at once: the first try finds out that it's needed)
        s.d.add_missing = True  # (Add on the Dashboard)
        now = s.start()
    assert now["state"] == "running" and {"needed-1.0.jar", "asking-1.0.jar", "added-1.0.jar"} <= s.jars(), now


def _refused_mod(s, modrinth) -> None:
    """Add Fresh, whose file asks for a mod that nobody has: no update gets in with it."""
    modrinth.project("FRESHFRE", "fresh", "Fresh")
    modrinth.version("FRESHFRE", "1.0", ["1.21.1"], filename="fresh-1.0.jar", content=_fabric("fresh", "nowhere"))
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "fresh"})[0] == 200


@AUTO
@pytest.mark.parametrize("then", ["Start", "Update"])
def test_a_removal_beside_a_mod_that_is_refused(server, modrinth, then, auto):
    """Extra was removed, and nothing asks for it: it isn't said that the server needs it, and it goes with the next update (#735)."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    remove(s, "extra")
    _refused_mod(s, modrinth)
    now = update(s)
    said = now["last_job"]["message"]
    assert "fresh 1.0 needs nowhere" in said and "still installed" not in said and m.lock.needed == [], said
    remove(s, "fresh")
    now = s.start() if then == "Start" else update(s)
    assert "extra-1.0.jar" not in s.jars() and "fresh-1.0.jar" not in s.jars(), now


@AUTO
def test_the_mod_to_blame_goes_though_another_is_refused(server, modrinth, auto):
    """Bad Mod stops the server. Removed, it goes with the next start, whatever an update says of Fresh (#735)."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    s.blame(f"badmod-1.0.jar|{BUG}")
    p = s.start()["problem"]
    s.press_remove(p, "Bad Mod")
    _refused_mod(s, modrinth)
    now = s.start()
    assert now["state"] == "running" and s.jars().isdisjoint({"badmod-1.0.jar", "itslib-1.0.jar", "fresh-1.0.jar"}), now


def test_only_the_mod_that_is_asked_for_is_said_to_be_needed(server, modrinth):
    """Two were removed; a file of a mod that stays asks for a library that only came with the first (#735)."""
    s, m = server, server.d.m
    modrinth.project("ASKINGAS", "asking", "Asking")
    modrinth.version("ASKINGAS", "1.0", ["1.21.1"], filename="asking-1.0.jar", content=_fabric("asking", "itslib"))
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "asking"})[0] == 200
    s.d.add_missing = True
    assert s.start()["state"] == "running" and "asking-1.0.jar" in s.jars()
    remove(s, "badmod", "extra")
    said = update(s)["last_job"]["message"]
    assert "asking 1.0 needs itslib" in said and f"Bad Mod {NEEDED}" in said.split("\n") and m.lock.needed == ["modrinth:BADBADBA"], said
    update(s)
    assert "extra-1.0.jar" not in s.jars() and {"badmod-1.0.jar", "itslib-1.0.jar"} <= s.jars()


@AUTO
def test_two_mods_that_only_players_can_run(server, auto):
    """The first is moved to Players; then the second is named, and moved too (#650)."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    s.blame(*(f"{x}-1.0.jar|{PLAYERS_ONLY}" for x in ("badmod", "extra")))
    for name in ("Bad Mod", "Extra"):
        p = s.start()["problem"]
        action = next(a for a in p["actions"] if a["kind"] == "players-only" and a["name"] == name)
        assert s.c.post("/api/servers/alpha/problem/fix", {"kind": "players-only", "filename": action["filename"]})[0] == 200
    assert s.start()["state"] == "running"
    assert not {x for x in s.jars() if x.startswith(("badmod", "itslib", "extra"))}
    assert set(m.config.client.only) == {"modrinth:BADBADBA", "modrinth:OPTIONAL"}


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
    assert server.start()["state"] == "running" and server.jars() == before - {"extra-1.0.jar"} and len(tried) == 1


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


# ------------------------------------------------------------- each mod by itself (#657, #659, #660, #661)
NEEDED = "is still installed, though it's off the mod list: the server didn't start without it."


def remove(s, *slugs: str) -> None:
    """Remove, on the Mods page."""
    for slug in slugs:
        assert s.c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": slug})[0] == 200


def update(s, how: str = "Update") -> dict:
    """Press Update, or (``look``) Craft Conductor's own check, with Start with the computer on: how it is after it."""
    status = lambda: s.c.get("/api/servers/alpha/status")[1]  # noqa: E731
    s.d.last_job, s.d.autostart = None, how == "look"
    if how == "look":
        assert s.d.submit("update check", s.d.check_for_updates, False, None)
    else:
        assert s.c.post("/api/servers/alpha/updates/apply", {})[0] == 200
    wait_for(lambda: s.d.last_job is not None and status()["job"] is None, timeout=90)
    s.d.autostart = False
    return status()


def needs_bad_mod(s, *more: str) -> None:
    """Bad Mod was removed, and is back: the server doesn't start without it."""
    s.blame("!badmod-1.0.jar|it is needed")
    remove(s, "badmod")
    now = s.start()
    assert now["state"] == "running" and "badmod-1.0.jar" in s.jars() and s.d.m.lock.needed == ["modrinth:BADBADBA"]
    assert now["last_job"]["message"].split("\n")[-1] == f"Bad Mod {NEEDED}"  # (said, where Start was pressed)
    s.blame("!badmod-1.0.jar|it is needed", *more)


@AUTO
@pytest.mark.parametrize("how", ["Start", "Update", "look"])
def test_a_guess_is_not_taken_along_with_the_mod_to_blame(server, how, auto):
    """Extra stops the server. Bad Mod was removed too, once, and the server needs it: that one is tried first (#659)."""
    s = server
    if how == "look" and not auto:
        pytest.skip("Craft Conductor's own look changes nothing then")
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    s.blame(f"extra-1.0.jar|{BUG}", "!badmod-1.0.jar|it is needed")
    p = s.start()["problem"]
    remove(s, "badmod")
    s.press_remove(p, "Extra")
    now = s.start() if how == "Start" else update(s, how)
    assert now["state"] == "running" and "badmod-1.0.jar" in s.jars() and "extra-1.0.jar" not in s.jars(), now
    assert NEEDED in now["last_job"]["message"]


def test_remove_again_is_for_that_mod_only(server):
    """Extra was tried and put back, as it wasn't sure who stopped the server; then it goes for good, and Bad Mod, removed
    once meanwhile, doesn't go with it (#659)."""
    s, m = server, server.d.m
    s.blame("!badmod-1.0.jar|it is needed")
    remove(s, "badmod", "extra")
    assert s.start()["state"] == "running" and {"badmod-1.0.jar", "extra-1.0.jar"} <= s.jars()
    s.d.stop_server()
    m.took_off("modrinth:BADBADBA")  # (that one is a first press again)
    assert m.take_off_again("modrinth:OPTIONAL") and m.lock.blamed == ["modrinth:OPTIONAL"]
    assert {x.key for x in m.lock.mods} - {x.key for x in m.without_unlisted().mods} == {"modrinth:OPTIONAL"}
    assert s.start()["state"] == "running" and "badmod-1.0.jar" in s.jars() and "extra-1.0.jar" not in s.jars()


@AUTO
def test_start_names_your_own_file_when_the_update_after_it_fails(server, monkeypatch, auto):
    """Your own build, put over Extra's file, stops the server, and Extra is removed: the file is kept, switched off, and
    Start says so, also when the update that comes next doesn't go in (#804)."""
    s = server
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    mine = _fabric("extra") + b"mine"
    (s.d.m.mods_dir / "extra-1.0.jar").write_bytes(mine)
    s.blame(f"extra-1.0.jar|{BUG}")
    s.press_remove(s.start()["problem"], "Extra")
    monkeypatch.setattr(s.d, "check_for_updates", offline)
    now = s.start()
    assert now["state"] == "running" and "extra-1.0.jar" not in s.jars()
    kept = "Same file name as the update's, so kept but switched off: extra-1.0 (2).jar"
    assert now["last_job"]["message"].split("\n") == ["started", *(["no internet"] if auto else []), kept]
    assert (s.d.m.mods_dir / "extra-1.0 (2).jar.disabled").read_bytes() == mine
    s.d.stop_server()
    assert s.start()["last_job"]["message"].split("\n")[-1] != kept  # (said once)


def test_a_start_that_works_names_what_a_failed_one_kept(server):
    """Two mods stop the server, both with a file of your own: the start that works names both (#804)."""
    s = server
    for name in ("extra", "badmod"):
        (s.d.m.mods_dir / f"{name}-1.0.jar").write_bytes(_fabric(name) + b"mine")
    s.blame(f"extra-1.0.jar|{BUG}", f"badmod-1.0.jar|{BUG}")
    s.press_remove(s.start()["problem"], "Extra")
    now = s.start()
    assert now["state"] != "running" and now["problem"]["title"].startswith("Bad Mod")
    s.press_remove(now["problem"], "Bad Mod")
    now = s.start()
    assert now["state"] == "running"
    kept = "Same file name as the update's, so kept but switched off: "
    assert now["last_job"]["message"].split("\n") == ["started", kept + "extra-1.0 (2).jar", kept + "badmod-1.0 (2).jar"]


@pytest.mark.parametrize("noted", [None, "broken", [1], {"a": 1}], ids=["by an earlier version", "a word", "numbers", "names"])
def test_a_lock_file_that_does_not_say_which_mod_was_to_blame(server, noted):
    """Then nobody is: the removed mod is tried first, and Remove once more is for good."""
    s, m = server, server.d.m
    s.blame(f"badmod-1.0.jar|{BUG}", f"extra-1.0.jar|{BUG}")
    p = s.start()["problem"]
    assert m.lock.blamed == ["modrinth:BADBADBA"] == lockmod.load(m.config.root).blamed
    path = m.config.root / lockmod.LOCK_NAME
    data = json.loads(path.read_text())
    del data["blamed"]
    path.write_text(json.dumps(data if noted is None else {**data, "blamed": noted}))
    m.lock = lockmod.load(m.config.root)
    assert m.lock.blamed == [] and m.didnt_start()
    s.press_remove(p, "Bad Mod")
    p = s.start()["problem"]
    assert "badmod-1.0.jar" in s.jars()
    s.press_remove(p, "Bad Mod")
    assert s.start()["problem"]["title"] == "Extra stopped the server" and "badmod-1.0.jar" not in s.jars()


@pytest.mark.parametrize("how", ["Start", "Update", "look"])
def test_an_update_goes_in_beside_a_mod_that_stays(server, modrinth, how):
    """With Auto-update on. Bad Mod is off the list and the server needs it: the others' updates, and a mod that's added, go in,
    and it's said that Bad Mod is still there (#657)."""
    s = server
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    modrinth.versions["GOODGOOD"].pop(), modrinth.versions["SHAREDLI"].pop()
    modrinth._publish("GOODGOOD"), modrinth._publish("SHAREDLI")
    needs_bad_mod(s)
    before = s.jars()
    now = update(s)
    assert now["last_job"]["message"] == "up to date" and s.jars() == before  # (nothing to do isn't an occasion to say it)
    modrinth.version("GOODGOOD", "1.1", ["1.21.1"], filename="good-1.1.jar", deps=["SHAREDLI"])
    modrinth.project("ADDEDADD", "added", "Added Mod")
    modrinth.version("ADDEDADD", "1.0", ["1.21.1"], filename="added-1.0.jar")
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "added"})[0] == 200
    if how == "Start":
        s.d.stop_server()
    now = s.start() if how == "Start" else update(s, how)
    assert now["state"] == "running" and s.jars() == before - {"good-1.0.jar"} | {"good-1.1.jar", "added-1.0.jar"}, now
    assert now["last_job"]["ok"] and now["last_job"]["message"].split("\n")[1:] == [f"Bad Mod {NEEDED}"]


@pytest.mark.parametrize("how", ["Start", "Update"])
def test_a_mod_is_not_kept_for_an_update_that_failed(server, modrinth, how):
    """Bad Mod is removed, and Good Mod's new build, which goes in with that, doesn't start: Bad Mod isn't what was missing (#750)."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    s.blame(f"good-1.1.jar|{BUG}")
    remove(s, "badmod")
    now = s.start() if how == "Start" else update(s)
    assert "rolled back" in now["last_job"]["message"] and NEEDED not in now["last_job"]["message"]
    assert now["state"] == ("running" if how == "Start" else "stopped") and s.jars() == REST and m.lock.needed == []
    s.blame()  # (put right, with no newer build)
    now = update(s)
    assert now["last_job"]["ok"] and NEEDED not in now["last_job"]["message"]
    assert s.jars() == {"good-1.1.jar", "extra-1.0.jar"}


def test_a_mod_that_is_needed_stays_after_an_update_that_failed(server, modrinth):
    """The same, and the server doesn't start without Bad Mod either: it was tried on its own, once (#750)."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    before = s.jars()
    s.blame("!badmod-1.0.jar|it is needed", f"good-1.1.jar|{BUG}")
    remove(s, "badmod")
    now = s.start()
    assert now["state"] == "running" and s.jars() == before and m.lock.needed == ["modrinth:BADBADBA"]
    assert now["last_job"]["message"].split("\n")[-1] == f"Bad Mod {NEEDED}"
    tries, start = [], m.start_server
    m.start_server = lambda lock=None: (tries.append(lock), start(lock))[1]
    s.d.stop_server()
    assert s.start()["state"] == "running" and s.jars() == before
    assert tries and all("modrinth:BADBADBA" in {x.key for x in lock.mods} for lock in tries if lock)  # (not tried without it again)


def test_the_same_mod_from_another_site_takes_its_place(server):
    """The one that was put back isn't kept beside it: two of one mod don't start."""
    s, m = server, server.d.m
    needs_bad_mod(s)
    plan = m.planner().plan_for("1.21.1")
    assert "badmod-1.0.jar" in {x.filename for x in plan.mods} and "itslib-1.0.jar" in {x.filename for x in plan.mods}
    planner = m.planner()
    planner.config.mods.append(configmod.ModSpec("modrinth", "extra"))
    for x in m.lock.mods:
        if x.key == "modrinth:BADBADBA":
            x.name = "Extra"  # (as the list has it, from the other site)
    assert "badmod-1.0.jar" not in {x.filename for x in planner.plan_for("1.21.1").mods}


def test_a_mod_that_is_added_and_removed_again_is_tried_again(server):
    """It was put back once; since then it may well do without."""
    s = server
    needs_bad_mod(s)
    s.d.stop_server()
    s.blame()
    assert s.start()["state"] == "running" and "badmod-1.0.jar" in s.jars()  # (nothing has changed: it isn't tried)
    s.d.stop_server()
    assert s.c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "badmod"})[0] == 200
    remove(s, "badmod")
    assert s.start()["state"] == "running" and s.jars() == REST


@AUTO
@pytest.mark.parametrize("why", ["**** FAILED TO BIND TO PORT!", "java.lang.OutOfMemoryError: Java heap space",
                                 "There is insufficient memory for the Java Runtime Environment to continue.",
                                 "java.io.IOException: There is not enough space on the disk",
                                 "You need to agree to the EULA in order to run the server."],
                         ids=["port", "memory", "no memory for Java", "full disk", "EULA"])
def test_a_try_that_met_something_else_is_done_again(server, tmp_path, monkeypatch, why, auto):
    """That says nothing about the removed mod: the next start takes it off (#675). Until then, not each hourly look tries it,
    and the starts that fail leave no backup behind, there or where they're copied to."""
    s, m = server, server.d.m
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    copies = tmp_path / "copies"
    copies.mkdir()
    configmod.set_value(m.config.path, "backups", "copy_to", json.dumps(str(copies)))
    m.reload_config()

    def backups():
        return [sorted(p.name for p in folder.rglob("*.tar.gz*")) for folder in (m.config.backups.dir, copies)]
    s.blame("|" + why)
    remove(s, "badmod")
    if auto:  # (Good Mod's update is tried with it, once: that one's backup stays, as any update's does)
        assert s.start()["state"] == "stopped"
    before = backups()
    for _ in range(3):
        now = s.start()
        assert now["state"] == "stopped" and "badmod-1.0.jar" in s.jars() and m.lock.needed == []
        assert NEEDED not in now["last_job"]["message"] and backups() == before
    with monkeypatch.context() as mp:
        mp.setattr(m, "apply", lambda *a, **kw: pytest.fail("the hourly look tried it again"))
        now = update(s, "look")
    assert now["state"] == "stopped" and now["last_job"]["ok"], now["last_job"]
    s.blame()
    assert s.start()["state"] == "running" and not {"badmod-1.0.jar", "itslib-1.0.jar"} & s.jars()
    assert [len(x) - len(y) for x, y in zip(backups(), before)] == [2, 2]  # (the backup with its note, and the copies of both, #702)


def test_the_backup_stays_while_it_still_has_to_be_put_back(server, monkeypatch):
    """The port was taken, and putting the backup back failed too: the next start needs that one, and takes the mod off."""
    s, m = server, server.d.m
    there = set(m.config.backups.dir.glob("*.tar.gz"))
    s.blame("|**** FAILED TO BIND TO PORT!")
    remove(s, "badmod")
    with monkeypatch.context() as mp:
        mp.setattr(backup, "restore", lambda *a: (_ for _ in ()).throw(backup.RestoreError("in use")))
        result = m.apply(m.without_unlisted(), restart=True)
    assert not result.ok and m.journal_path.exists() and set(m.config.backups.dir.glob("*.tar.gz")) - there == {result.backup}
    assert s.start()["state"] == "stopped" and not m.journal_path.exists()  # (put back now, and the port is still taken)
    s.blame()
    assert s.start()["state"] == "running"
    assert not {"badmod-1.0.jar", "itslib-1.0.jar"} & s.jars() and not m.lock.needed and not m.lock.failed_plans


def give_up(s, monkeypatch) -> dict:
    """The server runs, crashes, and doesn't start any more over Bad Mod, until Craft Conductor gives up (here: at once)."""
    monkeypatch.setattr(daemon, "MAX_CRASHES", 1)
    told = []
    s.d.m.notifier.listeners.append(told.append)
    assert s.start()["state"] == "running"
    s.blame(f"badmod-1.0.jar|{BUG}")
    s.d.proc.proc.kill()
    wait_for(lambda: any("not restarting" in x for x in told) and s.d.job is None, timeout=60)
    s.d.crashes.clear()
    return s.c.get("/api/servers/alpha/status")[1]


@pytest.mark.parametrize("then, runs", [("Update", True), ("look", True), ("Stop, Update", False), ("hours over, Update", False),
                                        ("only an update, look", False), ("only an update, Update", True)])
def test_an_update_starts_a_server_that_gave_up(server, modrinth, monkeypatch, then, runs):
    """Not someone who stopped it: the mod to blame goes with the update, and it's started again (#660)."""
    import datetime
    s = server
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    now = give_up(s, monkeypatch)
    assert now["state"] == "stopped" and not now["want_running"] and now["problem"]["title"] == "Bad Mod stopped the server", now
    modrinth.version("GOODGOOD", "1.2", ["1.21.1"], filename="good-1.2.jar")
    if "only an update" in then:
        s.blame()  # (whatever it was)
    else:
        s.press_remove(now["problem"], "Bad Mod")
    if "Stop" in then:
        s.d.stop_server()
    if "hours" in then:
        monkeypatch.setattr(s.d, "_run_schedules", lambda idle: None)  # (by this computer's clock)
        s.d.m.config.schedule.hours_on, s.d.m.config.schedule.hours, s.d._hours_was_on = True, ["tue 10:00-11:00"], True
        s.d._run_hours(datetime.datetime(2026, 12, 22, 12, 0), True)
    now = update(s, then.rsplit(" ", 1)[-1])
    assert now["state"] == ("running" if runs else "stopped"), now
    assert "good-1.2.jar" in s.jars() and ("badmod-1.0.jar" in s.jars()) == ("only an update" in then)
    assert (now["problem"] is None) == ("only an update" not in then), now  # (a crash's stays, unless its mod is gone)


def none_go_in(s, http, modrinth, monkeypatch) -> None:
    """Press Update for a newer Good Mod, three times: its file can't be downloaded, there's no room for the backup, the mods
    don't fit together. Each is refused before the server's files are touched."""
    modrinth.version("GOODGOOD", "1.2", ["1.21.1"], filename="good-1.2.jar")
    url = next(x for x in http.files if x.endswith("good-1.2.jar"))
    for refuse in (lambda mp: mp.delitem(http.files, url),
                   lambda mp: mp.setattr(s.d.m, "_no_room_for_backup", lambda: "no room"),
                   lambda mp: mp.setattr(s.d.m, "mod_problems", lambda *a: [SimpleNamespace(text="Good Mod needs Other Mod", needs="othermod")])):
        with monkeypatch.context() as mp:
            refuse(mp)
            now = update(s)
        assert not now["last_job"]["ok"] and "good-1.2.jar" not in s.jars(), now["last_job"]
        assert now["state"] == "stopped" and not now["want_running"], now


@pytest.mark.parametrize("off, then", [("Stop", "Update"), ("Stop", "look"), ("stop typed", "Update"), ("hours over", "Update")])
def test_a_server_that_was_stopped_stays_off_after_an_update_that_did_not_go_in(server, http, modrinth, monkeypatch, off, then):
    """It was taken for one that runs: the next update started it, also Craft Conductor's own hourly look (``look``)."""
    import datetime
    s, d = server, server.d
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    assert s.start()["state"] == "running"
    if off == "Stop":
        d.stop_server()
    elif off == "stop typed":
        d.proc.send("stop")
    else:
        monkeypatch.setattr(d, "_run_schedules", lambda idle: None)  # (by this computer's clock)
        d.m.config.schedule.hours_on, d.m.config.schedule.hours, d._hours_was_on = True, ["tue 10:00-11:00"], True
        d._run_hours(datetime.datetime(2026, 12, 22, 12, 0), True)
    wait_for(lambda: d.state == "stopped" and not d.want_running and d.job is None, timeout=60)
    none_go_in(s, http, modrinth, monkeypatch)
    s.blame(f"good-1.2.jar|{BUG}")  # (tried, and put back)
    now = update(s)
    assert "rolled back" in now["last_job"]["message"] and now["state"] == "stopped" and not now["want_running"], now
    modrinth.version("GOODGOOD", "1.3", ["1.21.1"], filename="good-1.3.jar")
    now = update(s, then)
    assert now["last_job"]["ok"] and "good-1.3.jar" in s.jars(), now["last_job"]
    assert now["state"] == "stopped" and not now["want_running"], now


def test_a_server_that_gave_up_is_still_one_after_an_update_that_did_not_go_in(server, http, modrinth, monkeypatch):
    """Craft Conductor's own look doesn't start it over an ordinary update, and Update does, as before (#660)."""
    s = server
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": True})[0] == 200
    give_up(s, monkeypatch)
    none_go_in(s, http, modrinth, monkeypatch)
    assert s.d.gave_up
    s.blame()
    now = update(s, "look")
    assert now["last_job"]["ok"] and "good-1.2.jar" in s.jars() and now["state"] == "stopped" and s.d.gave_up, now
    modrinth.version("GOODGOOD", "1.3", ["1.21.1"], filename="good-1.3.jar")
    now = update(s)
    assert "good-1.3.jar" in s.jars() and now["state"] == "running" and now["want_running"] and not s.d.gave_up, now


@AUTO
def test_a_library_of_a_mod_that_is_off_the_list(server, auto):
    """Bad Mod was removed, tried without and put back. Its Library stops the server: Remove asks, and takes both (#661)."""
    s = server
    assert s.c.post("/api/servers/alpha/settings", {"auto_upgrade": auto})[0] == 200
    needs_bad_mod(s)
    s.d.stop_server()
    s.blame(f"itslib-1.0.jar|{BUG}")
    p = s.start()["problem"]
    assert p["title"] == "Its Library stopped the server"
    press = {"kind": "remove-mod", "filename": "itslib-1.0.jar"}
    status, body, _ = s.c.post("/api/servers/alpha/problem/fix", press)
    assert (status, body.get("confirm")) == (409, "needed-by"), body
    assert body["error"] == "Its Library is needed by Bad Mod, so removing it removes that mod too. Continue?"
    status, body, _ = s.c.post("/api/servers/alpha/problem/fix", {**press, "with_needers": True})
    assert (status, body["message"]) == (200, "Its Library is off the list already: it's gone at the next start")
    now = s.start()
    assert now["state"] == "running" and now["problem"] is None and not {x for x in s.jars() if x.startswith(("badmod", "itslib"))}, now


def test_a_library_takes_a_mod_that_was_not_tried_along_only_after_a_try(server):
    """Bad Mod is off the list and needed, Good Mod is on it: both need Shared Library. Good Mod was never tried without."""
    s, m = server, server.d.m
    needs_bad_mod(s)
    s.d.stop_server()
    s.d.problem = {"kind": "crash", "cause": "mod", "title": "x", "words": "x", "evidence": "x", "time": 0.0, "actions": [
        {"kind": "remove-mod", "filename": "sharedlib-1.0.jar", "name": "Shared Library", "label": "Remove Shared Library"}]}
    press = {"kind": "remove-mod", "filename": "sharedlib-1.0.jar"}
    status, body, _ = s.c.post("/api/servers/alpha/problem/fix", press)
    assert status == 409 and body["error"].startswith("Shared Library is needed by Good Mod, Bad Mod, so removing it"), body
    assert s.c.post("/api/servers/alpha/problem/fix", {**press, "with_needers": True})[0] == 200
    assert m.lock.blamed == [] and m.lock.needed == []
    before = s.jars()
    assert s.start()["state"] == "running" and s.jars() == before


FABRIC = ("[12:00:01] [main/ERROR]: Incompatible mods found!\nnet.fabricmc.loader.impl.FormattedException: Some of your mods are "
          "incompatible with the game or each other!\nA potential solution has been determined, this may resolve your problem:\n\t - {fix}\n"
          "More details:\n\t - {said}\n\tat net.fabricmc.loader.impl.FormattedException.ofLocalized(FormattedException.java:51) ~[loader.jar:?]")
ENTRY = "[12:00:01] [main/ERROR]: Failed to start the minecraft server\njava.lang.RuntimeException: Could not execute entrypoint stage 'main'"


@pytest.mark.parametrize("said, blamed", [
    (FABRIC.format(fix="Replace mod 'Good' (good) 1.0 with any version that is compatible with 'Extra' (extra)",
                   said="Mod 'Extra' (extra) 1.0 is incompatible with any version of mod 'Good' (good), but a matching version is present: 1.0!"),
     {"good.jar", "extra.jar"}),
    (FABRIC.format(fix="Install good, any version.", said="Mod 'Extra' (extra) 1.0 requires any version of good, which is missing!"), {"extra.jar"}),
    (FABRIC.format(fix="Replace mod 'Good' (good) 1.0 with version 2.0 or later.",
                   said="Mod 'Extra' (extra) 1.0 requires version 2.0 or later of mod 'Good' (good), but only the wrong version is present: 1.0!"),
     None),
    (ENTRY + " due to errors, provided by 'extra' at 'com.extra.Main'!\n\tat com.good.Api.call(Api.java:3) ~[good.jar:?]", {"extra.jar"}),
    (ENTRY + "\n\tat com.good.Api.call(Api.java:3) ~[good.jar:?]\n\tat com.extra.Main.init(Main.java:3) ~[extra.jar:?]", set()),
    (ENTRY + "\n\tat com.good.Api.call(Api.java:3) ~[good.jar:?]", {"good.jar"}),
], ids=["two that don't go together", "one asks for what's missing", "another version", "its name, and another in the trace",
        "two in the trace", "one in the trace"])
def test_the_mods_that_a_start_failed_over(tmp_path, said, blamed):
    """Both of two that don't go together; the one that asks for a missing mod, not that one; and no guess between two."""
    (tmp_path / "mods").mkdir()
    for slug in ("good", "extra"):
        (tmp_path / "mods" / f"{slug}.jar").write_bytes(_fabric(slug))
    got = explain.over_which_mods(said.split("\n"), tmp_path, [])
    assert "extra.jar" in got if blamed is None else got == blamed, got
