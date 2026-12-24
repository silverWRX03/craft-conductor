"""The Dashboard's "What went wrong" gives this start's own reason, and blames a mod only for its own error (#620, #624, #625)."""

import textwrap
import time

import pytest

from craft_conductor import explain

import conftest
from test_hub import login
from test_web import wait_for

GOOD = "AAA-1.0.jar"
# Mixin says these of other mods' classes, on servers that work fine.
HARMLESS = """\
[12:00:00] [main/WARN]: Error loading class: net/minecraft/client/gui/screens/Screen (java.lang.ClassNotFoundException: net/minecraft/client/gui/screens/Screen)
[12:00:00] [main/WARN]: @Mixin target net.minecraft.client.gui.screens.Screen was not found othermod.mixins.json:ScreenMixin from mod othermod
"""
ENTRYPOINT = """\
[12:00:01] [main/ERROR]: Failed to start the minecraft server
java.lang.RuntimeException: Could not execute entrypoint stage 'main' due to errors, provided by 'goodmod' at 'com.example.good.GoodMod'!
\tat net.fabricmc.loader.impl.FabricLoaderImpl.lambda$invokeEntrypoints$2(FabricLoaderImpl.java:403) ~[fabric-loader-0.16.jar:?]
"""
BAD_SETTINGS = ENTRYPOINT + """\
Caused by: com.google.gson.JsonSyntaxException: Unterminated object at line 3 column 5 path $.blocks
\tat com.example.good.Config.load(Config.java:41) ~[AAA-1.0.jar:?]
"""
PLAYERS_ONLY = ENTRYPOINT + """\
Caused by: java.lang.NoClassDefFoundError: net/minecraft/client/gui/screens/Screen
\tat com.example.good.GoodMod.onInitialize(GoodMod.java:12) ~[AAA-1.0.jar:?]
"""
WHILE_RUNNING = """\
[12:10:00] [Server thread/ERROR]: Encountered an unexpected exception
java.lang.NoClassDefFoundError: net/minecraft/client/Minecraft
\tat com.example.good.WandItem.use(WandItem.java:77) ~[AAA-1.0.jar:?]
"""


@pytest.fixture
def server(hub_env):
    """A stopped server with Good Mod."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "goodmod"})[0] == 200
    s = Server(d, c)
    assert s.start()["state"] == "running"
    d.stop_server()
    return s


class Server:
    def __init__(self, d, c):
        self.d, self.c, self.dir = d, c, d.m.server_dir

    def says(self, before: str) -> None:
        """What the fake server does before it comes up (Python, with ``there``: whether Good Mod's file is)."""
        (self.dir / "fake_server.py").write_text(
            f"import os, pathlib, sys, threading, time\nthere = pathlib.Path('mods/{GOOD}').exists()\n"
            "with open('starts.txt', 'a') as f:\n    print(there, file=f)\n" + textwrap.dedent(before) + conftest.FAKE_SERVER)

    def starts(self) -> list[str]:
        """Each start since: whether Good Mod was there."""
        path = self.dir / "starts.txt"
        return path.read_text().split() if path.exists() else []

    def status(self) -> dict:
        return self.c.get("/api/servers/alpha/status")[1]

    def start(self) -> dict:
        """Press Start; how it went: the status once it runs, or once it didn't."""
        wait_for(lambda: self.status()["job"] is None, timeout=30)
        self.d.last_job = None
        assert self.c.post("/api/servers/alpha/server/start", {})[0] == 200
        wait_for(lambda: self.d.last_job is not None and self.status()["job"] is None, timeout=60)
        return self.status()


# ------------------------------------------------------------------- #620
def test_a_mod_is_not_players_only_for_another_mods_harmless_line(server):
    server.says(f"print({HARMLESS!r}, flush=True)\nif there:\n    print({BAD_SETTINGS!r}, flush=True)\n    sys.exit(1)\n")
    for _ in range(2):  # (starting again doesn't take it off)
        s = server.start()
        assert s["problem"]["cause"] == "mod" and s["problem"]["title"] == "Good Mod stopped the server", s
    assert server.starts() == ["True", "True"] and server.d.m.config.client.only == []


def test_one_that_does_only_run_on_players_computers_still_moves_by_itself(server):
    server.says(f"print({HARMLESS!r}, flush=True)\nif there:\n    print({PLAYERS_ONLY!r}, flush=True)\n    sys.exit(1)\n")
    p = server.start()["problem"]
    assert p["title"] == "Good Mod only runs on players' computers" and p["fixed"].startswith("Moved Good Mod to Players"), p
    assert "NoClassDefFoundError" in p["evidence"]
    assert server.start()["state"] == "running" and server.starts() == ["True", "False"]


def test_a_crash_while_people_play_moves_nothing_by_itself(server):
    """The restart after it goes on with the mod, also when that start fails for the same reason."""
    server.says(f"""\
        n = len(open('starts.txt').readlines())
        def crash():
            while not pathlib.Path('crash-now').exists():
                time.sleep(0.05)
            pathlib.Path('crash-now').unlink()
            print({WHILE_RUNNING!r}, flush=True)
            os._exit(1)
        if n == 2:  # (the restart after the crash)
            print({PLAYERS_ONLY!r}, flush=True)
            sys.exit(1)
        threading.Thread(target=crash, daemon=True).start()
        """)
    d = server.d
    d.stop_requested.wait = lambda t=None: time.sleep(min(t or 0, 0.05)) or d.stop_requested.is_set()  # (no pause before it)
    try:
        assert server.start()["state"] == "running"
        (server.dir / "crash-now").write_text("")
        wait_for(lambda: len(server.starts()) >= 3 and server.status()["state"] == "running" and not server.status()["job"], timeout=60)
    finally:
        del d.stop_requested.wait
    assert server.starts() == ["True"] * 3 and d.m.config.client.only == [] and not d.moved_to_players
    p = d.problem
    assert p["title"] == "Good Mod stopped the server" and "fixed" not in p, p
    assert [a["kind"] for a in p["actions"]] == ["players-only", "remove-mod"]
    # The button does what a failed start does by itself: off the server at the next start, after a backup.
    assert server.c.post("/api/servers/alpha/problem/fix", {"kind": "players-only", "filename": GOOD})[0] == 200
    d.stop_server()
    assert server.start()["state"] == "running" and server.starts()[-1] == "False"
    assert list(d.m.config.backups.dir.glob("*before-mod-updates*"))


@pytest.mark.parametrize("said, cause", [
    # NeoForge: the class it refused, by itself first, then in the mod's own error
    ("""[12:00:00] [main/ERROR] [RuntimeDistCleaner/DISTXFORM]: Attempted to load class net/minecraft/client/Minecraft for invalid dist DEDICATED_SERVER
[12:00:00] [main/ERROR] [FMLModContainer/LOADING]: Failed to create mod instance. ModID: goodmod, class com.example.good.GoodMod
java.lang.reflect.InvocationTargetException: null
Caused by: java.lang.RuntimeException: Attempted to load class net/minecraft/client/Minecraft for invalid dist DEDICATED_SERVER""", "players-only"),
    # ...or it was refused to another mod that carried on
    ("""[12:00:00] [main/ERROR] [RuntimeDistCleaner/DISTXFORM]: Attempted to load class net/minecraft/client/Minecraft for invalid dist DEDICATED_SERVER
[12:00:00] [main/ERROR] [FMLModContainer/LOADING]: Failed to create mod instance. ModID: goodmod, class com.example.good.GoodMod
java.lang.IllegalStateException: Registry is frozen""", "mod"),
    # it says so itself, apart from its error
    ("""[main/ERROR]: Good Mod is a client-side only mod, remove it from the server
[main/ERROR]: Failed to start the minecraft server
java.lang.IllegalStateException: no
\tat com.example.good.GoodMod.init(GoodMod.java:1) [AAA-1.0.jar:?]""", "players-only"),
    # another mod says it of itself
    ("""[main/WARN]: Mini Map is a client-side only mod, it does nothing here
[main/ERROR]: Failed to start the minecraft server
java.lang.IllegalStateException: no
\tat com.example.good.GoodMod.init(GoodMod.java:1) [AAA-1.0.jar:?]""", "mod"),
    # its own error, right after a harmless line and without a time of its own
    ("""[12:00:00] [main/WARN]: Error loading class: net/minecraft/client/Minecraft (java.lang.ClassNotFoundException: net/minecraft/client/Minecraft)
Exception in thread "main" java.lang.IllegalStateException: no
\tat com.example.good.GoodMod.init(GoodMod.java:1) [AAA-1.0.jar:?]""", "mod"),
])
def test_the_message_belongs_to_the_mod(said, cause, tmp_path):
    from types import SimpleNamespace
    import json
    import zipfile
    (tmp_path / "mods").mkdir()
    with zipfile.ZipFile(tmp_path / "mods" / GOOD, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": "goodmod", "name": "Good Mod"}))
    e = explain.explain(said.split("\n"), tmp_path, [SimpleNamespace(name="Good Mod", filename=GOOD)], kind="start")
    assert e["cause"] == cause and "Good Mod" in e["title"], e


def test_blamed_by_the_crash_report(tmp_path):
    """The report names the mod, the console has the error: they belong together when the error is that mod's."""
    from types import SimpleNamespace
    (tmp_path / "crash-reports").mkdir()
    (tmp_path / "crash-reports" / "crash-1.txt").write_text("Suspected Mods: Good Mod\n")
    mods = [SimpleNamespace(name="Good Mod", filename=GOOD), SimpleNamespace(name="Other", filename="other.jar")]
    for jar, cause in ((GOOD, "players-only"), ("other.jar", "mod")):
        said = ["[12:00:00] [main/ERROR]: oops", "java.lang.NoClassDefFoundError: net/minecraft/client/Minecraft", f"\tat x.Y(Y.java:1) [{jar}:?]"]
        assert explain.explain(said, tmp_path, mods, since=time.time() - 60, kind="start")["cause"] == cause


# ------------------------------------------------------------------- #625
OUT_OF_MEMORY = """\
if not pathlib.Path('more-memory').exists():
    pathlib.Path('crash-reports').mkdir(exist_ok=True)
    pathlib.Path('crash-reports/crash-1.txt').write_text('Suspected Mods: Good Mod')
    print('java.lang.OutOfMemoryError: Java heap space', flush=True)
    sys.exit(1)
"""
LISTENS = """\
import socket
p = dict(x.split('=', 1) for x in pathlib.Path('server.properties').read_text().splitlines() if '=' in x)
s = socket.socket()
try:
    s.bind((p.get('server-ip', '') or '127.0.0.1', int(p['server-port'])))
except OSError:
    print('[12:00:01] [Server thread/WARN]: **** FAILED TO BIND TO PORT!', flush=True)
    print('[12:00:01] [Server thread/WARN]: The exception was: java.net.BindException: Cannot assign requested address: bind', flush=True)
    print('[12:00:01] [Server thread/WARN]: Perhaps a server is already running on that port?', flush=True)
    sys.exit(1)
"""


def test_a_start_that_is_refused_gives_its_own_reason(server, monkeypatch):
    server.says(OUT_OF_MEMORY)
    assert server.start()["problem"]["cause"] == "memory"
    # The next one doesn't get as far as Minecraft: the EULA.
    (server.dir / "more-memory").write_text("")
    (server.dir / "eula.txt").write_text("eula=false\n")
    s = server.start()
    assert s["problem"]["cause"] == "eula" and s["problem"]["actions"][0]["kind"] == "eula", s["problem"]
    assert s["problem"]["evidence"] == "" and len(server.starts()) == 1  # (Minecraft said nothing)
    # (the button there; what it did stands in its place until the next start)
    assert server.c.post("/api/servers/alpha/problem/fix", {"kind": "eula", "accept": True})[0] == 200
    # A reason nobody has buttons for: the message says it, and the page has nothing older beside it (a crash report neither).
    with monkeypatch.context() as mp:
        mp.setattr(server.d.m, "new_process", lambda lock=None: (_ for _ in ()).throw(OSError("no such program")))
        s = server.start()
    assert s["problem"] is None and s["last_job"]["message"].startswith("no such program"), s
    # One that stops before that.
    server.d.problem = {"kind": "start", "cause": "memory", "title": "", "words": "", "actions": []}
    with monkeypatch.context() as mp:
        mp.setattr(server.d.hub, "before_start", lambda d: (_ for _ in ()).throw(RuntimeError("no room")))
        assert server.start()["problem"] is None
    assert server.start()["state"] == "running"


def test_started_with_the_version_from_before(server, modrinth):
    """An update that's tried on the way up, fails and is taken back: "started", and why it isn't the new one."""
    modrinth.version("AAA", "1.1", ["1.21.1"], filename="crash-goodmod-1.1.jar")  # (the fake server fails on it)
    s = server.start()
    assert s["state"] == "running" and s["last_job"]["ok"]
    first, why = s["last_job"]["message"].split("\n")
    assert first == "started" and why.startswith("Update failed and was rolled back ("), s["last_job"]
    assert [m.version_number for m in server.d.m.lock.mods] == ["1.0"]


def test_an_address_this_computer_does_not_have(server):
    from craft_conductor.properties import read_properties, write_properties
    import socket
    server.says(LISTENS)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = str(s.getsockname()[1])
    props = server.dir / "server.properties"

    def port_check():
        return next(x for x in server.c.get("/api/servers/alpha/doctor")[1]["checks"] if x["id"] == "port")

    for way in ("problem", "doctor"):
        write_properties(props, {"server-ip": "203.0.113.9", "server-port": port})
        s = server.start()
        p = s["problem"]
        assert s["state"] == "stopped" and p["cause"] == "server-ip" and "server-ip" in p["words"], p
        line = port_check()
        assert line["status"] == "bad" and line["action"] == "server-ip" and "server-ip" in line["detail"], line
        if way == "problem":
            status, r, _ = server.c.post("/api/servers/alpha/problem/fix", {"kind": p["actions"][0]["kind"]})
        else:
            status, r, _ = server.c.post("/api/servers/alpha/doctor/fix", {"action": line["action"]})
        assert status == 200, r
        assert read_properties(props)["server-ip"] == "" and read_properties(props)["server-port"] == port
        assert port_check()["status"] == "ok"
        assert server.start()["state"] == "running"
        server.d.stop_server()
    # Only its owner may: it can open the server to more people than before.
    from craft_conductor import access
    assert access.body_needs("/api/problem/fix", {"kind": "server-ip"}) == [access.OWNER]


def test_an_address_that_is_right_or_a_name_is_left_alone(tmp_path):
    from craft_conductor.doctor import foreign_address
    assert [x for x in ("", " ", "127.0.0.1", "0.0.0.0", "mc.example.com") if foreign_address(x)] == []
    said = ["**** FAILED TO BIND TO PORT!", "Address already in use: bind"]
    for ip, cause in (("127.0.0.1", "port"), ("203.0.113.9", "server-ip")):
        (tmp_path / "server.properties").write_text(f"server-ip={ip}\n")
        assert explain.explain(said, tmp_path, kind="start")["cause"] == cause
    assert explain.explain(said, kind="start")["cause"] == "port"


# ------------------------------------------------------------------- #624
REFUSED = ("java.lang.UnsupportedClassVersionError: com/example/good/GoodMod has been compiled by a more recent version of the Java "
           "Runtime (class file version 69.0), this version of the Java Runtime only recognizes class file versions up to 65.0")


def _with_class(path, mod_id="goodmod", name="Good Mod", cls="com/example/good/GoodMod"):
    import json
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": mod_id, "name": name}))
        z.writestr(cls + ".class", b"")
    return path


def test_the_mod_that_needs_a_newer_java_is_named(server):
    """Java's own words name a class: the mod whose file has it. The button that picks the Java would change nothing."""
    assert server.d.m.config.java_version is None
    server.says(f"if there:\n    print('Exception in thread \"main\" ' + {REFUSED!r}, flush=True)\n    sys.exit(1)\n")
    _with_class(server.dir / "mods" / GOOD)
    p = server.start()["problem"]
    assert p["cause"] == "mod" and p["title"] == "Good Mod needs a newer Java" and "another version" in p["words"], p
    assert [(a["kind"], a["filename"]) for a in p["actions"]] == [("remove-mod", GOOD)] and "class file version 69" in p["evidence"]
    assert server.c.post("/api/servers/alpha/problem/fix", {"kind": "remove-mod", "filename": GOOD})[0] == 200
    assert server.start()["state"] == "running" and server.starts() == ["True", "False"]


def test_a_java_chosen_by_hand_that_is_too_old(server):
    """The button is for this: Minecraft doesn't run at all, and picking the Java by itself puts it right."""
    from craft_conductor import config as configmod
    m = server.d.m
    configmod.set_value(m.config.path, "java", "version", str(m.lock.java_major - 4))
    m.reload_config()
    p = server.start()["problem"]
    assert p["cause"] == "java" and [a["kind"] for a in p["actions"]] == ["java-auto"] and p["evidence"] == "", p
    assert server.c.post("/api/servers/alpha/problem/fix", {"kind": "java-auto"})[0] == 200
    assert m.config.java_version is None and server.start()["state"] == "running"


def test_which_mod_needs_the_newer_java(tmp_path):
    from types import SimpleNamespace
    (tmp_path / "mods").mkdir()
    _with_class(tmp_path / "mods" / GOOD)
    _with_class(tmp_path / "mods" / "mine.jar", "mine", "Mine", "org/mine/Main")
    mods = [SimpleNamespace(name="Good Mod", filename=GOOD)]

    def says(*lines):
        return explain.explain([*lines], tmp_path, mods, kind="start", java_auto=False)

    # The class is another mod's than the one that was loading: a file of your own is switched off.
    e = says("[main/ERROR]: Could not execute entrypoint stage 'main' due to errors, provided by 'goodmod'",
             "Caused by: java.lang.UnsupportedClassVersionError: org/mine/Main has been compiled by a more recent version of the Java Runtime")
    assert e["title"] == "Mine needs a newer Java" and [a["kind"] for a in e["actions"]] == ["disable-jar"]
    # A class in none of the files (one of a library inside a mod): the mod the error is about.
    e = says("[main/ERROR]: Could not execute entrypoint stage 'main' due to errors, provided by 'goodmod'",
             "Caused by: java.lang.UnsupportedClassVersionError: lib/Inside has been compiled by a more recent version of the Java Runtime")
    assert e["title"] == "Good Mod needs a newer Java"
    # Nobody named: said so, without a button that does nothing.
    e = says("java.lang.UnsupportedClassVersionError: lib/Inside has been compiled by a more recent version of the Java Runtime")
    assert e["cause"] == "java" and e["actions"] == [] and "lib/Inside" in e["evidence"]
    # A class a mod looked for and didn't need isn't the reason.
    e = says("[main/WARN]: Error loading class: lib/Inside (java.lang.UnsupportedClassVersionError: lib/Inside has been compiled by a "
             "more recent version of the Java Runtime)", "[main/ERROR]: oops", f"\tat x.Y(Y.java:1) [{GOOD}:?]")
    assert e["title"] == "Good Mod stopped the server"
