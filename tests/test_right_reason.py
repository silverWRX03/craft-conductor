"""The Dashboard's "What went wrong" gives this start's own reason, and blames a mod only for its own error (#620, #624, #625)."""

import textwrap
import time
from types import SimpleNamespace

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


def test_a_start_that_fails_over_players_parts_moves_nothing_by_itself(server):
    """The owner's decision: the Dashboard says which mod it was, and has the buttons. The mod may have run here for long
    (as this one did), and only fail since its settings changed: the world may have its blocks."""
    told = []
    server.d.m.notifier.listeners.append(told.append)
    server.says(f"print({HARMLESS!r}, flush=True)\nif there:\n    print({PLAYERS_ONLY!r}, flush=True)\n    sys.exit(1)\n")
    for _ in range(2):
        p = server.start()["problem"]
        assert p["cause"] == "players-only" and p["title"] == "Good Mod stopped the server" and "fixed" not in p, p
        # What happened, why, that nothing was changed, and what each button does: the person decides.
        assert "a server has no screen" in p["words"] and "can't tell which" in p["words"] and "Nothing has been changed" in p["words"]
        assert "NoClassDefFoundError" in p["evidence"] and "NoClassDef" not in p["words"]
        assert [a["label"] for a in p["actions"]] == ["Move Good Mod to players' mods", "Remove Good Mod"]
        assert "still in your friends' download" in p["actions"][0]["note"] and "out of your friends' download" in p["actions"][1]["note"]
        assert "blocks and items" in p["note"] and "a backup is made first" in p["note"]
    assert server.d.m.config.client.only == []
    said = "The server didn't start: Good Mod stopped it. Nothing has been changed: the Dashboard explains why, and has buttons to choose what to do."
    from craft_conductor.push import kind_of
    assert told == [said] * 2 and kind_of(said) == "crash"  # (a phone that only hears about crashes gets it too)
    assert server.c.post("/api/servers/alpha/problem/fix", {"kind": "players-only", "filename": GOOD})[0] == 200
    assert server.start()["state"] == "running" and server.starts() == ["True", "True", "False"]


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
    d, told = server.d, []
    d.m.notifier.listeners.append(told.append)
    d.stop_requested.wait = lambda t=None: time.sleep(min(t or 0, 0.05)) or d.stop_requested.is_set()  # (no pause before it)
    try:
        assert server.start()["state"] == "running"
        (server.dir / "crash-now").write_text("")
        wait_for(lambda: len(server.starts()) >= 3 and server.status()["state"] == "running" and not server.status()["job"], timeout=60)
    finally:
        del d.stop_requested.wait
    assert server.starts() == ["True"] * 3 and d.m.config.client.only == []
    crashes = [x.split("\n") for x in told if "has buttons" in x]  # (it, and the restart that failed: no message besides the crash's own)
    assert len(crashes) == 2 and all(x[0].startswith("Server crashed") for x in crashes), told
    assert all(x[1].startswith("Good Mod stopped the server. Nothing has been changed") for x in crashes), told
    p = d.problem
    assert p["title"] == "Good Mod stopped the server" and "fixed" not in p, p
    assert [a["kind"] for a in p["actions"]] == ["players-only", "remove-mod"]
    # The button: off the server at the next start, after a backup.
    assert server.c.post("/api/servers/alpha/problem/fix", {"kind": "players-only", "filename": GOOD})[0] == 200
    d.stop_server()
    assert server.start()["state"] == "running" and server.starts()[-1] == "False"
    assert list(d.m.config.backups.dir.glob("*before-mod-updates*"))


@pytest.mark.parametrize("how", ["removed", "moved to players", "a file of your own, switched off", "with the card's own button"])
def test_the_card_goes_with_the_mod(server, how):
    """After a crash, with the server running again, the mod is taken off, on the Mods page mostly: what the card says and
    offers is so for as long as the mod is there."""
    d, post = server.d, lambda x, b: server.c.post(f"/api/servers/alpha/{x}", b)
    own = "own" in how
    name = "mine-1.0.jar" if own else GOOD
    if own:
        _with_class(server.dir / "mods" / name, "mine", "Mine", "com/mine/Main")
    crash = WHILE_RUNNING.replace(GOOD, name)
    assert server.start()["state"] == "running"
    d._explain(crash.split("\n"), "crash")
    p = server.status()["problem"]
    assert p["title"] == ("mine-1.0" if own else "Good Mod") + " stopped the server" and len(p["actions"]) == 2, p
    if own:
        assert post("mods/jar", {"name": name, "action": "disable"})[0] == 200
        assert server.status()["problem"] is None  # (its file is off right away)
    elif "button" in how:
        assert post("problem/fix", {"kind": "remove-mod", "filename": GOOD})[0] == 200
        assert "gone at the next" in server.status()["problem"]["fixed"]
    else:
        assert post(*{"removed": ("mods/remove", {"source": "modrinth", "id": "goodmod"}),
                      "moved to players": ("mods/side", {"key": "modrinth:AAA", "side": "players"})}[how])[0] == 200
        assert server.status()["problem"] == p  # (it's there until the next start)
    assert post("server/restart", {})[0] == 200
    wait_for(lambda: server.status()["job"] is None and server.status()["state"] == "running", timeout=60)
    assert not (server.dir / "mods" / name).exists()
    assert server.status()["problem"] is None and d.problem is None  # (nor back later, with the mod)
    assert post("problem/fix", {"kind": p["actions"][0]["kind"], "filename": name})[0] == 409
    d.stop_server()


def test_of_several_to_blame_the_ones_that_are_gone_have_no_button(server):
    d, mods = server.d, server.dir / "mods"
    for mod in ("berry", "cherry"):
        _with_class(mods / f"{mod}.jar", mod, mod, f"com/{mod}/Main")
    d._explain(["[main/ERROR]: Failed to start the minecraft server", "java.lang.IllegalStateException: no", "\tat com.berry.Main.a(M.java:1) ~[berry.jar:?]",
                "\tat com.cherry.Main.a(M.java:1) ~[cherry.jar:?]"], "crash")
    names = lambda: [a["name"] for a in (d.shown_problem or {"actions": []})["actions"]]  # noqa: E731
    assert names() == ["berry", "cherry"], d.problem
    (mods / "cherry.jar").rename(mods / "cherry.jar.disabled")
    assert names() == ["berry"] and d.shown_problem["title"] == d.problem["title"]
    (mods / "cherry.jar.disabled").rename(mods / "cherry.jar")
    (mods / "berry.jar").unlink()  # (the one it's about)
    assert d.shown_problem is None
    d.problem = {**d.problem, "fixed": "berry.jar switched off (from the next restart)"}
    assert d.shown_problem["fixed"]  # (chosen on the card: it says so, with Start, until the next start)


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


# How Fabric 26.x, NeoForge 26.2 and Forge 1.20.1 say which mod the start failed over.
SCREEN = "java.lang.NoClassDefFoundError: net/minecraft/client/gui/screens/Screen"
REFUSES = "java.lang.RuntimeException: Attempted to load class net/minecraft/client/gui/screens/Screen for invalid dist DEDICATED_SERVER"


def fabric(mod, error, more=""):
    return (f"[12:00:03] [main/ERROR]: Failed to start the minecraft server\n"
            f"java.lang.RuntimeException: Could not execute entrypoint stage 'main' due to errors, provided by '{mod}' at 'com.{mod}.Main'!\n"
            "\tat net.fabricmc.loader.impl.FabricLoaderImpl.lambda$invokeEntrypoints$0(FabricLoaderImpl.java:418)\n"
            "\tat knot//net.minecraft.server.Main.main(Main.java:114)\n"
            f"{more}Caused by: {error}\n\tat knot//com.{mod}.Main.onInitialize(Main.java:4)\n\t... 7 more")


def neoforge(mod, error):
    return (f"[12:00:03] [modloading-worker-0/ERROR] [ne.ne.fm.ja.FMLModContainer/LOADING]: Failed to create mod instance. ModID: {mod}, class com.{mod}.Main\n"
            f"{error}\n\tat TRANSFORMER/{mod}@1.0/com.{mod}.Main.<init>(Main.java:4) ~[{mod}.jar:1.0] {{re:classloading}}\n"
            "[12:00:04] [main/ERROR] [minecraft/Main]: Failed to start the minecraft server\n"
            f"net.neoforged.fml.ModLoadingException: Loading errors encountered:\n\t- {mod.title()} ({mod}) has failed to load correctly\n\t  {error}\n\n"
            "\tat net.neoforged.fml.ModLoader.waitForFuture(ModLoader.java:253) ~[loader-11.0.13.jar:11.0] {}\n"
            "[12:00:04] [main/INFO] [ne.ne.fm.lo.FMLLoader/]: Closing FML Loader 70573fa\n"
            "[12:00:04] [main/INFO] [ne.ne.fm.ModLoader/]: Clearing ModLoader\n"
            "net.neoforged.fml.startup.FatalStartupException: Couldn't find Minecraft server thread. Startup likely failed.\n"
            "\tat net.neoforged.fml.startup.Server.main(Server.java:23)")


def forge(mod, error):
    return (f"[24Dec2026 12:00:03.120] [modloading-worker-0/ERROR] [net.minecraftforge.fml.javafmlmod.FMLModContainer/LOADING]: Failed to create mod instance. ModID: {mod}, class com.{mod}.Main\n"
            f"java.lang.reflect.InvocationTargetException: null\n\tat java.lang.reflect.Constructor.newInstance(Constructor.java:480) ~[?:?] {{}}\n"
            f"Caused by: {error}\n\tat com.{mod}.Main.<init>(Main.java:4) ~[{mod}.jar%23180!/:1.0] {{re:classloading}}\n\t... 9 more\n"
            "[24Dec2026 12:00:04.001] [main/FATAL] [net.minecraftforge.server.loading.ServerModLoader/]: Crash report saved to ./crash-reports/crash-2026-12-24_12.00.04-fml.txt\n"
            "[24Dec2026 12:00:04.010] [main/ERROR] [net.minecraft.server.Main/FATAL]: Failed to start the minecraft server\n"
            f"net.minecraftforge.fml.LoadingFailedException: Loading errors encountered: [\n\t{mod.title()} ({mod}) has failed to load correctly\n\u00a77{error}\n]\n"
            "\tat net.minecraftforge.fml.ModLoader.waitForTransition(ModLoader.java:246) ~[fmlcore-1.20.1-47.3.0.jar%23141!/:?] {}")


LOADERS = [(fabric, SCREEN), (neoforge, SCREEN), (neoforge, REFUSES), (forge, REFUSES)]


@pytest.fixture
def two_mods(tmp_path):
    """Blocky (it adds blocks) and Broken; what Minecraft said, explained."""
    from types import SimpleNamespace
    import json
    import zipfile
    (tmp_path / "mods").mkdir()
    mods = []
    for mod in ("blocky", "broken"):
        with zipfile.ZipFile(tmp_path / "mods" / f"{mod}.jar", "w") as z:
            z.writestr("fabric.mod.json", json.dumps({"id": mod, "name": mod.title()}))
        mods.append(SimpleNamespace(name=mod.title(), filename=f"{mod}.jar"))
    return lambda text, kind="start", **more: explain.explain(text.split("\n"), tmp_path, mods, kind=kind, **more)


def caught(error):
    """An error that Blocky printed and got over."""
    return ("[12:00:00] [main/ERROR]: Couldn't set up the recipe viewer, going on without it\n"
            f"{error}\n\tat TRANSFORMER/blocky@1.0/com.blocky.compat.Viewer.<init>(Viewer.java:9) ~[blocky.jar:?]\n")


@pytest.mark.parametrize("loader, error", LOADERS)
def test_the_mod_the_start_failed_over(two_mods, loader, error):
    for kind in ("start", "crash"):  # (the same words: it's never sure that only players need it)
        e = two_mods(loader("blocky", error), kind=kind)
        assert e["cause"] == "players-only" and e["title"] == "Blocky stopped the server" and "It looks like" in e["words"] and e["note"], e
        assert [a["label"] for a in e["actions"]] == ["Move Blocky to players' mods", "Remove Blocky"]


@pytest.mark.parametrize("first", ["blocky", "broken"])
def test_two_mods_that_fail_in_one_start(two_mods, first):
    """NeoForge names each in a message of its own."""
    errors = {"blocky": SCREEN, "broken": "java.lang.IllegalStateException: config/broken.json: unexpected end of file"}
    each = [f"[12:00:03] [modloading-worker-0/ERROR] [ne.ne.fm.ja.FMLModContainer/LOADING]: Failed to create mod instance. ModID: {m}, class com.{m}.Main\n{errors[m]}"
            for m in sorted(errors, key=lambda m: m != first)]
    e = two_mods("\n".join(each) + "\n[12:00:04] [main/ERROR] [minecraft/Main]: Failed to start the minecraft server\n"
                 "net.neoforged.fml.ModLoadingException: Loading errors encountered:\n" + "\n".join(f"\t- {m.title()} ({m}) has failed to load correctly\n\t  {x}" for m, x in errors.items()))
    assert "only runs on" not in e["title"] + e["words"]
    if first == "blocky":
        assert e["cause"] == "players-only" and e["title"] == "Blocky stopped the server" and "can't tell which" in e["words"], e
    else:
        assert e["cause"] == "mod" and e["title"] == "These mods look to blame: Broken, Blocky", e


@pytest.mark.parametrize("loader, error", LOADERS)
def test_an_error_a_mod_got_over(two_mods, loader, error):
    other = "java.lang.IllegalStateException: config/broken.json: unexpected end of file"
    # Another mod stops the start: that one is named first, and Blocky isn't one that only players run.
    e = two_mods(caught(error) + loader("broken", other))
    assert e["cause"] == "mod" and "Broken" in e["title"].split(",")[0] and e["actions"][0]["name"] == "Broken", e
    # Minecraft went on, and ended without a word.
    e = two_mods(caught(error) + "[12:00:05] [main/INFO]: Preparing spawn area: 12%")
    assert e["cause"] == "mod", e
    # It was the last thing printed: explained, with the button.
    e = two_mods(caught(error).rstrip("\n"))
    assert e["cause"] == "players-only" and e["title"] == "Blocky stopped the server", e
    assert e["actions"][0]["label"] == "Move Blocky to players' mods"


def test_errors_of_two_mods_in_one(two_mods):
    """Fabric adds the second mod's error to the first one's, without the second mod's name."""
    second = f"\tSuppressed: {SCREEN}\n\t\tat knot//com.blocky.Main.onInitialize(Main.java:4)\n\t\t... 7 more\n"
    e = two_mods(fabric("broken", "java.lang.IllegalStateException: no", more=second))
    assert e["cause"] == "mod" and e["title"] == "Broken stopped the server", e
    # One that another mod printed right after, without a time of its own.
    e = two_mods(fabric("broken", "java.lang.IllegalStateException: no") + f"\n{SCREEN}\n\tat knot//com.blocky.Viewer.close(Viewer.java:4)")
    assert e["cause"] == "mod" and e["title"] == "Broken stopped the server", e


@pytest.mark.parametrize("said, itself", [
    ("Blocky is a client-side only mod, it does nothing here", True), ("Mod 'Blocky' (blocky) 1.0 is a client only mod.", True),
    ("(blocky) Blocky only works on the client", True), ("Blocky only runs on the client side!", True),
    ("Blocky Deco is a client-side only mod, it does nothing here", False), ("Deco for Blocky is a client only mod", False),
    ("Blocky: fancy leaves only works on the client", False), ("Blocky-Deco is a client-only mod", False),
    ("Blocky only works on the client if fancy leaves are on", False), ("Blocky is not a client-only mod", False)])
def test_what_a_mod_says_of_itself(two_mods, said, itself):
    """Its whole name, in a sentence about the mod."""
    e = two_mods(f"[12:00:00] [main/WARN]: {said}\n" + fabric("blocky", "java.lang.IllegalStateException: bad settings"))
    assert e["cause"] == ("players-only" if itself else "mod"), e
    assert ("Blocky says that it's only for players' computers" in e["words"]) == itself and "can't tell" not in e["words"], e


def test_one_that_took_too_long_to_start_is_only_explained(server):
    """Our own time limit ended it, on a slow computer: also when an error of its own was the last thing said (#620)."""
    server.says(f"""\
        n = len(open('starts.txt').readlines())
        if there and n < 3:
            print({PLAYERS_ONLY!r} if n == 2 else {PLAYERS_ONLY!r}.replace('Failed to start the minecraft server', 'No recipe viewer').replace('Could not execute', 'No'), flush=True)
            time.sleep(120)
        """)
    d, told = server.d, []
    d.m.notifier.listeners.append(told.append)
    d.m.config.server.startup_timeout, d.m.config.server.stop_timeout = 5, 1
    for _ in range(2):
        p = server.start()["problem"]
        assert p["cause"] == "players-only" and "fixed" not in p and not told, (p, told)
        assert [a["kind"] for a in p["actions"]] == ["players-only", "remove-mod"]
    d.m.config.server.startup_timeout = 60
    assert server.start()["state"] == "running"
    assert server.starts() == ["True"] * 3 and d.m.config.client.only == []


def test_one_that_was_stopped_while_it_started_is_only_explained(server):
    """ "stop" typed in its console: not a start that failed by itself, whatever it said before (#620)."""
    server.says(f"if there:\n    print({PLAYERS_ONLY!r}, flush=True)\n    sys.stdin.readline()\n    sys.exit(0)\n")
    d = server.d
    wait_for(lambda: server.status()["job"] is None, timeout=30)
    d.last_job = None
    assert server.c.post("/api/servers/alpha/server/start", {})[0] == 200
    wait_for(lambda: d.proc and d.proc.running and any("NoClassDef" in x for x in d.proc.tail()), timeout=30)
    d.proc.send("stop")
    wait_for(lambda: d.last_job is not None, timeout=30)
    assert "fixed" not in d.problem and d.m.config.client.only == [], d.problem


def test_whether_minecraft_ended_by_itself(tmp_path):
    import sys
    from craft_conductor.process import ServerProcess

    def ran(code, then=lambda p: None):
        p = ServerProcess([sys.executable, "-c", code], tmp_path, echo=False)
        p.start()
        then(p)
        if code != "input()":
            wait_for(lambda: not p.running, timeout=30)
        said = p.ended_by_itself()
        p.stop(1)
        return said, p.tail()

    said, lines = ran("import sys\nfor n in range(300): print(n)\nsys.exit(1)")
    assert said and lines[-1] == "299"  # (all it said has been read)
    assert not ran("input()")[0]  # (still running)
    assert not ran("input(); print()", lambda p: p.send("stop"))[0]
    assert not ran("input(); print()", lambda p: p.stop(5))[0]
    if sys.platform != "win32":  # (another program ended it)
        assert not ran("import time; time.sleep(60)", lambda p: p.proc.kill())[0]


CRASHES = """\
n = len(open('starts.txt').readlines())
def crash():
    while not pathlib.Path('crash-now').exists():
        time.sleep(0.05)
    pathlib.Path('crash-now').unlink()
    if n == 1:
        pathlib.Path('crash-reports').mkdir(exist_ok=True)
        pathlib.Path('crash-reports/crash-1.txt').write_text('Suspected Mods: Good Mod')
    os._exit(1)
threading.Thread(target=crash, daemon=True).start()
"""


def test_an_earlier_crashs_report_says_nothing_about_this_one(server):
    server.says(CRASHES)
    d, told = server.d, []
    d.m.notifier.listeners.append(told.append)
    d.stop_requested.wait = lambda t=None: time.sleep(min(t or 0, 0.05)) or d.stop_requested.is_set()  # (no pause before the restart)
    try:
        assert server.start()["state"] == "running"
        for n in (1, 2):
            (server.dir / "crash-now").write_text("")
            wait_for(lambda: len(server.starts()) == n + 1 and server.status()["state"] == "running" and not server.status()["job"], timeout=60)
            assert (d.problem is not None and d.problem["title"] == "Good Mod stopped the server") == (n == 1), d.problem
    finally:
        del d.stop_requested.wait
    first, second = [x for x in told if x.startswith("Server crashed")]
    assert "Good Mod" in first and "Good Mod" not in second


def test_the_last_starts_report_says_nothing_about_this_one(server):
    """Pressed again at once; and a report that looks newer than it is (a disk with another computer's clock)."""
    import os
    server.says("""\
        if len(open('starts.txt').readlines()) == 1:
            pathlib.Path('crash-reports').mkdir(exist_ok=True)
            pathlib.Path('crash-reports/crash-1.txt').write_text('Suspected Mods: Good Mod')
        print('[12:00:00] [main/INFO]: Loading', flush=True)
        sys.exit(1)
        """)
    assert server.start()["problem"]["title"] == "Good Mod stopped the server"
    assert server.start()["problem"] is None
    os.utime(server.dir / "crash-reports" / "crash-1.txt", (time.time() + 900,) * 2)
    assert server.start()["problem"] is None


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


def _with_class(path, mod_id="goodmod", name="Good Mod", cls="com/example/good/GoodMod", major=69):
    import json
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": mod_id, "name": name}))
        z.writestr(cls + ".class", b"\xca\xfe\xba\xbe\0\0" + major.to_bytes(2, "big"))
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
    # Two mods with a copy of the same class: the one built for the newer Java is meant. When both are, nobody is blamed.
    _with_class(tmp_path / "mods" / "berry.jar", "berry", "Berry", "org/shared/Json")
    shared = REFUSED.replace("com/example/good/GoodMod", "org/shared/Json")
    for major, title in ((61, "Berry needs a newer Java"), (69, "A mod needs a newer Java")):
        _with_class(tmp_path / "mods" / "apple.jar", "apple", "Apple", "org/shared/Json", major=major)
        e = says("[main/ERROR]: Failed to start the minecraft server", shared, "\tat com.berry.Main.init(Main.java:3) ~[berry.jar:?]")
        assert e["title"] == title and [a["filename"] for a in e["actions"]] == ["berry.jar"] * (major == 61), e
    # A class in none of the files: nobody, whoever was loading.
    e = says("[main/ERROR]: Could not execute entrypoint stage 'main' due to errors, provided by 'goodmod'",
             "Caused by: java.lang.UnsupportedClassVersionError: lib/Inside has been compiled by a more recent version of the Java Runtime")
    assert e["cause"] == "java" and e["title"] == "A mod needs a newer Java" and e["actions"] == [] and "lib/Inside" in e["evidence"]
    # Nobody named: said so, without a button that does nothing.
    e = says("java.lang.UnsupportedClassVersionError: lib/Inside has been compiled by a more recent version of the Java Runtime")
    assert e["cause"] == "java" and e["actions"] == [] and "lib/Inside" in e["evidence"]
    # A class a mod looked for and didn't need isn't the reason.
    e = says("[main/WARN]: Error loading class: lib/Inside (java.lang.UnsupportedClassVersionError: lib/Inside has been compiled by a "
             "more recent version of the Java Runtime)", "[main/ERROR]: oops", f"\tat x.Y(Y.java:1) [{GOOD}:?]")
    assert e["title"] == "Good Mod stopped the server"


NO_ONES_CLASS = ENTRYPOINT + "Caused by: java.lang.UnsupportedClassVersionError: lib/Inside has been compiled by a more recent version of the Java Runtime\n"
GOT_OVER_IT = "[12:00:00] [main/WARN]: (goodmod) no colours\njava.lang.IllegalStateException: no\n\tat com.example.good.Look.at(Look.java:1) ~[AAA-1.0.jar:?]\n"
PORT_TAKEN = GOT_OVER_IT + "[12:00:02] [Server thread/WARN]: **** FAILED TO BIND TO PORT!\n"
FAR_BACK = PLAYERS_ONLY + "".join(f"[12:00:02] [main/INFO]: closing {n}\n" for n in range(30))


@pytest.mark.parametrize("kind", ["start", "crash"])
@pytest.mark.parametrize("said, title", [
    (NO_ONES_CLASS, "A mod needs a newer Java"), (PORT_TAKEN, "Another program is using the server's port"),
    (PLAYERS_ONLY, "Good Mod stopped the server"), (BAD_SETTINGS, "Good Mod stopped the server"), (FAR_BACK, "Good Mod stopped the server"),
    ("[12:00:00] [main/ERROR]: oops\n", None)], ids=["nobody's class", "the port", "players' only", "its settings", "said long before", "nothing known"])
def test_the_messages_say_what_the_dashboard_says(server, kind, said, title):
    """The start's error, a crash's notification, Activity and the report name the reason that the Dashboard gives, and no other mod."""
    d, told = server.d, []
    d.m.notifier.listeners.append(told.append)
    dies = f"print({said!r}, flush=True)\n    os._exit(1)\n"
    if kind == "start":
        server.says(f"if there:\n    {dies}")
        p, message = server.start()["problem"], d.last_job["message"]
        assert message.split("\n")[0] == "server did not finish starting" + (f". {title}:" if title else ":"), message
    else:
        d.m.config.restart_on_crash = False
        server.says("def crash():\n    while not pathlib.Path('crash-now').exists():\n        time.sleep(0.05)\n"
                    f"    {dies}threading.Thread(target=crash, daemon=True).start()\n")
        assert server.start()["state"] == "running"
        (server.dir / "crash-now").write_text("")
        wait_for(lambda: any(x.startswith("Server stopped unexpectedly") for x in told), timeout=60)
        p, message = d.problem, next(x for x in told if x.startswith("Server stopped unexpectedly"))
        reason = "Good Mod stopped the server. Nothing has been changed" if p and p["cause"] == "players-only" else f"What went wrong: {title}"
        assert message.split("\n")[1].startswith(reason) if title else "What went wrong" not in message, message
    assert (p and p["title"]) == title, p
    if kind == "start" and title:
        assert all(x in message for x in p["evidence"].split("\n")), message  # (however much was printed after it)
    report = max((d.m.config.state_dir / "logs").glob("*.txt"), key=lambda x: x.stat().st_mtime).read_text(encoding="utf-8")
    activity = [e["message"] for e in server.c.get("/api/servers/alpha/events")[1]["events"]]
    for text in (message, report, "\n".join(activity)):
        assert "It looks like" not in text and (not title or title in text), text


def _with_inside(path, name, *inside):
    """A mod's file with these files in it: (where, bytes)."""
    import zipfile
    _with_class(path, name.lower(), name, f"com/{name.lower()}/Main", major=65)
    with zipfile.ZipFile(path, "a") as z:
        for where, data in inside:
            z.writestr(where, data)
    return path.read_bytes()


@pytest.fixture
def libraries(tmp_path):
    """Apple and Berry, and a library's file for each Java; explain's answer to a start that ended over the library's class."""
    (tmp_path / "mods").mkdir()
    lib = {major: _with_class(tmp_path / f"lib-{major}.jar", "shared", "Shared", "org/shared/Json", major=major).read_bytes() for major in (65, 69)}
    mods = tmp_path / "mods"

    def says(text):
        return explain.explain(text.split("\n"), tmp_path, [], kind="start", java_auto=False)
    return SimpleNamespace(old=lib[65], new=lib[69], apple=mods / "apple.jar", berry=mods / "berry.jar", says=says, dir=tmp_path)


OVER_APPLE = ("[12:00:03] [main/ERROR]: Failed to start the minecraft server\njava.lang.RuntimeException: Could not execute entrypoint stage 'main' "
              "due to errors, provided by 'apple' at 'com.apple.Main'!\nCaused by: " + REFUSED.replace("com/example/good/GoodMod", "org/shared/Json")
              + "\n\tat com.apple.Main.onInitialize(Main.java:12) ~[apple.jar:?]")


@pytest.mark.parametrize("folder", ["META-INF/jars", "META-INF/jarjar"])
@pytest.mark.parametrize("deep", [False, True], ids=["inside", "inside a library inside"])
def test_a_library_inside_a_mod_needs_the_newer_java(libraries, folder, deep):
    """Berry carries the class that Java refused; Apple, which was loading, has an older copy, a damaged library or none."""
    x = libraries
    new = _with_inside(x.dir / "outer.jar", "Outer", (f"{folder}/lib.jar", x.new)) if deep else x.new
    _with_inside(x.berry, "Berry", (f"{folder}/more.jar", new))
    for inside in ([], [(f"{folder}/lib.jar", x.old)], [(f"{folder}/lib.jar", b"PK damaged")], [(f"{folder}/lib.jar", x.new[:-30])]):
        _with_inside(x.apple, "Apple", *inside)
        e = x.says(OVER_APPLE)
        assert e["title"] == "Berry needs a newer Java" and [(a["kind"], a["filename"]) for a in e["actions"]] == [("disable-jar", "berry.jar")], e
    # Both carry it: nobody is blamed, and there's no button that could take the wrong one off.
    _with_inside(x.apple, "Apple", (f"{folder}/lib.jar", x.new))
    e = x.says(OVER_APPLE)
    assert e["title"] == "A mod needs a newer Java" and e["actions"] == [], e


def test_each_library_is_looked_at_once(libraries, monkeypatch):
    """Many mods carry the same library: a big mods folder isn't read over and over."""
    import zipfile
    x, read = libraries, []
    for n in range(12):
        _with_inside(x.dir / "mods" / f"mod{n}.jar", f"Mod{n}", ("META-INF/jars/lib.jar", x.old))
    _with_inside(x.berry, "Berry", ("META-INF/jars/lib.jar", x.new))
    whole = zipfile.ZipFile.read
    monkeypatch.setattr(zipfile.ZipFile, "read", lambda self, name, *a: read.append(getattr(name, "filename", name)) or whole(self, name, *a))
    assert x.says(OVER_APPLE)["title"] == "Berry needs a newer Java"
    assert read.count("META-INF/jars/lib.jar") == 2


@pytest.mark.parametrize("why, title", [
    ("java.lang.IllegalStateException: config/berry.json is broken\n\tat com.berry.Main.onInitialize(Main.java:9) ~[berry.jar:?]", "Berry stopped the server"),
    ("java.lang.IllegalStateException: something else\n\tat net.minecraft.server.Main.main(Main.java:9)", "A mod needs a newer Java"),
], ids=["another mod's", "nobody's"])
def test_a_mod_that_got_over_it_isnt_blamed(libraries, why, title):
    """Apple can do without a class for a newer Java, and says so; the start fails over something else."""
    x = libraries
    _with_inside(x.apple, "Apple", ("META-INF/jars/lib.jar", x.new))
    _with_inside(x.berry, "Berry")
    e = x.says("[12:00:02] [main/WARN]: (apple) no support for other mods\n" + REFUSED.replace("com/example/good/GoodMod", "org/shared/Json")
               + "\n\tat com.apple.Main.look(Main.java:9) ~[apple.jar:?]\n[12:00:02] [main/INFO]: Loading 40 mods\n"
               f"[12:00:03] [main/ERROR]: Failed to start the minecraft server\n{why}")
    assert e["title"].lower() == title.lower() and all(a["filename"] == "berry.jar" for a in e["actions"]), e


NOBODYS = "java.lang.IllegalStateException: Registry is already frozen\n\tat net.minecraft.core.MappedRegistry.register(MappedRegistry.java:1)"
CRASHED = ("[13:00:00] [Server thread/ERROR]: Encountered an unexpected exception\nnet.minecraft.ReportedException: Ticking entity\n"
           "\tat net.minecraft.server.MinecraftServer.tick(MinecraftServer.java:1)\nCaused by: java.lang.NullPointerException: x\n"
           "\tat net.minecraft.world.entity.Entity.tick(Entity.java:1)\n"
           "[13:00:00] [Server thread/ERROR]: This crash report has been saved to: /x/crash-1.txt")


@pytest.mark.parametrize("ending, reported, title", [
    ("[12:00:03] [main/ERROR]: Failed to start the minecraft server\n" + NOBODYS, False, "A mod needs a newer Java"),
    (CRASHED, False, "A mod needs a newer Java"),
    ("[12:00:03] [main/ERROR] [net.minecraft.server.Main/]: Failed to start the minecraft server\n"
     "net.neoforged.fml.ModLoadingException: Loading errors encountered:\n" + NOBODYS, False, "A mod needs a newer Java"),
    (neoforge("berry", "java.lang.IllegalStateException: berry.toml is broken"), False, "Berry stopped the server"),
    (CRASHED, True, "Berry stopped the server"),
], ids=["start", "crash", "neoforge", "neoforge, berry", "crash, its report names berry"])
def test_others_that_got_over_an_error_arent_blamed_either(libraries, ending, reported, title):
    """Cherry printed an error too, and got over it, as Berry did: only what ended Minecraft, or its crash report, names a mod."""
    x = libraries
    _with_inside(x.apple, "Apple", ("META-INF/jars/lib.jar", x.new))
    _with_inside(x.berry, "Berry")
    _with_inside(x.dir / "mods" / "cherry.jar", "Cherry")
    if reported:
        (x.dir / "crash-reports").mkdir()
        (x.dir / "crash-reports" / "crash-1.txt").write_text("Description: Ticking entity\n\n\tat com.berry.Main.tick(Main.java:7) ~[berry.jar:?]\n")
    got_over = "".join(f"[12:00:01] [main/ERROR]: ({mod}) going on without it\n{error}\n\tat com.{mod}.Main.load(Main.java:5) ~[{mod}.jar:?]\n"
                       "[12:00:01] [main/INFO]: Loading 40 mods\n" for mod, error in (
                           ("cherry", "java.lang.IllegalStateException: no settings yet"), ("berry", "java.lang.IllegalStateException: no settings yet"),
                           ("apple", REFUSED.replace("com/example/good/GoodMod", "org/shared/Json"))))
    lines, since = (got_over + ending).split("\n"), time.time() - 60
    e = explain.explain(lines, x.dir, [], since=since, java_auto=False)
    named = ["berry.jar"] if title.startswith("Berry") else []
    assert e["title"].lower() == title.lower() and [a["filename"] for a in e["actions"]] == named, e
    assert not reported or "Main.tick" in e["evidence"], e
    assert explain.over_a_mod(lines, x.dir, [], since, java_auto=False) == (bool(named) and not reported)
