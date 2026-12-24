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
