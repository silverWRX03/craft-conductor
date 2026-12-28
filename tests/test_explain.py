"""What went wrong: plain words and fix buttons when a server crashes or won't start."""

import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import explain

from test_configs import damaged_jars
from test_hub import login
from test_web import wait_for


def test_common_causes_in_plain_words():
    e = explain.explain(["java.lang.OutOfMemoryError: Java heap space"])
    assert e["cause"] == "memory" and e["actions"][0]["kind"] == "memory-up"
    assert explain.explain(["**** FAILED TO BIND TO PORT!"])["actions"][0]["kind"] == "port"
    assert explain.explain(["java.lang.UnsupportedClassVersionError: net/minecraft/Main has been compiled by a more recent "
                            "version of the Java Runtime"])["cause"] == "java"
    assert explain.explain(["[Server thread/WARN]: Failed to load level.dat"])["actions"][0]["kind"] == "backups"
    # Minecraft 26.x words a damaged level.dat differently (#286)
    damaged = explain.explain(["[Server thread/ERROR]: Failed to load world data. World files may be corrupted. Shutting down.",
                               "java.util.zip.ZipException: Not in GZIP format"])
    assert damaged["cause"] == "world" and damaged["actions"][0]["kind"] == "backups"
    assert explain.explain(["You need to agree to the EULA in order to run the server."])["cause"] == "eula"
    assert explain.explain(["[Server thread/INFO]: Done (1.0s)!"]) is None


def test_a_missing_mod_is_offered():
    fabric = ["Incompatible mods found!", " - Mod 'Create' (create) 0.5.1 requires any version of mod 'Architectury' (architectury), which is missing!"]
    e = explain.explain(fabric)
    assert e["cause"] == "missing" and e["actions"] == [{"kind": "add-mod", "id": "architectury", "name": "Architectury", "label": "Add Architectury"}]
    neo = ["\tMod ID: 'flywheel', Requested by: 'create', Expected range: '[1.0,)', Actual version: '[MISSING]'"]
    assert explain.explain(neo)["actions"][0]["id"] == "flywheel"
    # Fabric Loader 0.19 names only the missing mod's id, and may list Minecraft itself first (#494)
    fabric19 = ["Incompatible mods found!",
                " - Mod 'Cobblemon: Mega Showdown' (mega_showdown) 1.2.1+1.8.1+1.21.1-release requires version 1.21.2 or later of minecraft, which is missing!",
                " - Mod 'Cobblemon: Mega Showdown' (mega_showdown) 1.2.1+1.8.1+1.21.1-release requires version 13.0.8 or later of architectury, which is missing!"]
    e = explain.explain(fabric19, None, [SimpleNamespace(name="Cobblemon: Mega Showdown", filename="mega_showdown.jar")])
    assert e["cause"] == "missing" and e["actions"] == [{"kind": "add-mod", "id": "architectury", "name": "architectury", "label": "Add architectury"}]


def test_the_mod_to_blame_gets_a_button():
    mods = [SimpleNamespace(name="Lithium", filename="lithium.jar")]
    lines = ["java.lang.NoSuchMethodError: foo", "\tat me.jellysquid.Lithium.x(Lithium.java:3) [lithium.jar:?]"]
    e = explain.explain(lines, None, mods)
    assert e["cause"] == "mod" and e["actions"] == [{"kind": "remove-mod", "filename": "lithium.jar", "name": "Lithium", "label": "Remove Lithium"}]


def crash(*frames, error="java.lang.IllegalStateException: boom"):
    """How Minecraft 26.1 and later (Log4j 2.25) says it: without the files' names."""
    return ["[14:03:11] [Server thread/INFO]: alice joined the game",
            "[14:03:12] [Server thread/ERROR]: Encountered an unexpected exception", error, *(f"\tat {x}" for x in frames),
            "\tat knot//net.minecraft.server.MinecraftServer.tickServer(MinecraftServer.java:1002)",
            "\tat net.minecraft.server.MinecraftServer.runServer(MinecraftServer.java:796)",
            "\tat java.base/java.lang.Thread.run(Unknown Source)",
            "[14:03:12] [Server thread/ERROR]: This crash report has been saved to: /srv/crash-reports/crash-1-server.txt",
            "[14:03:12] [Server thread/INFO]: Stopping server"]


@pytest.fixture
def three_mods(tmp_path):
    for name, classes in {"boom": ["com/example/Boom", "shaded/Lib"], "other": ["org/other/Bus", "shaded/Lib", "net/minecraft/server/MinecraftServer"],
                          "calm": ["com/calm/Calm"]}.items():
        (tmp_path / "mods").mkdir(exist_ok=True)
        with zipfile.ZipFile(tmp_path / "mods" / f"{name}-1.0.jar", "w") as z:
            z.writestr("fabric.mod.json", f'{{"id": "{name}", "name": "{name.capitalize()} Mod"}}')
            for x in classes:
                z.writestr(f"{x}.class", b"")
    return tmp_path


@pytest.mark.parametrize("frames, blamed", [
    (["com.example.Boom.lambda$onInitialize$0(Boom.java:14)"], ["Boom Mod"]),
    (["knot//com.example.Boom.tick(Boom.java:14)", "knot//shaded.Lib.run(Lib.java:3)"], ["Boom Mod"]),
    (["com.example.Boom$$Lambda/0x000000000eefaf48.run(Unknown Source)", "org.other.Bus.post(Bus.java:3)", "com.example.Boom.tick(Boom.java:1)"],
     ["Other Mod", "Boom Mod"]),
    (["shaded.Lib.run(Lib.java:3)"], []),  # (in two of them: which one's it is, nobody knows)
    ([], []),
])
def test_newer_minecraft_doesnt_name_the_file_beside_an_errors_lines(three_mods, frames, blamed):
    got = explain.explain(crash(*frames), three_mods)
    assert [a["name"] for a in (got or {}).get("actions", [])] == blamed, got
    if len(blamed) == 1:
        assert got["title"] == f"{blamed[0]} stopped the server" and got["actions"][0]["kind"] == "disable-jar" and "com.example.Boom" in got["evidence"]


def test_an_error_that_a_mod_got_over_blames_nobody_there_either(three_mods):
    calm = ["[14:00:00] [Server thread/ERROR]: Calm couldn't read its settings", "java.io.IOException: x", "\tat com.calm.Calm.read(Calm.java:3)"]
    assert [a["name"] for a in explain.explain(calm + crash("com.example.Boom.tick(Boom.java:14)"), three_mods)["actions"]] == ["Boom Mod"]
    assert explain.explain([*calm, "[14:00:05] [Server thread/INFO]: alice joined the game"], three_mods) is None


def test_players_parts_are_known_there_too(three_mods):
    error = "java.lang.NoClassDefFoundError: net/minecraft/client/Minecraft"
    got = explain.explain(crash("com.example.Boom.tick(Boom.java:14)", error=error), three_mods)
    assert (got["cause"], [a["kind"] for a in got["actions"]]) == ("players-only", ["jar-to-players", "disable-jar"]), got


def test_a_start_with_damaged_mod_files_says_what_minecraft_said(hub_env):
    """It said "Error -3 while decompressing data", and What went wrong stayed empty."""
    hub, c = hub_env
    login(c)
    mods = hub.get("alpha").m.server_dir / "mods"
    for path, data in damaged_jars(mods):
        path.write_bytes(data)
    c.post("/api/servers/alpha/server/start", {})   # (a mod's file that can't be read stops nothing by itself)
    wait_for(lambda: c.get("/api/servers/alpha/status")[1]["state"] == "running", timeout=30)
    c.post("/api/servers/alpha/server/stop", {})
    wait_for(lambda: c.get("/api/servers/alpha/status")[1]["state"] == "stopped", timeout=30)
    (mods / "crash-1.0.jar").write_bytes(b"PK")
    c.post("/api/servers/alpha/server/start", {})
    wait_for(lambda: (s := c.get("/api/servers/alpha/status")[1]).get("problem") or (s["job"] is None and s["last_job"] and not s["last_job"]["ok"]), timeout=30)
    s = c.get("/api/servers/alpha/status")[1]
    assert s["problem"] and s["problem"]["cause"] == "mod" and s["problem"]["title"] == "crash-1.0 stopped the server", s["last_job"]


def test_the_mod_that_needs_a_newer_java_is_found_beside_damaged_ones(tmp_path):
    (tmp_path / "mods").mkdir()
    a_class = b"\xca\xfe\xba\xbe\0\0\0\x41" + bytes(range(256))
    for path, data in damaged_jars(tmp_path / "mods", "com/example/Good.class", a_class):
        if not path.name.startswith("packed") or path.name.endswith("-0.jar"):   # (where nothing of the class can be read)
            path.write_bytes(data)
    with zipfile.ZipFile(tmp_path / "mods" / "zz-newer-java.jar", "w") as z:   # (looked at last)
        z.writestr("com/example/Good.class", a_class)
    said = "java.lang.UnsupportedClassVersionError: com/example/Good has been compiled by a more recent version of the Java Runtime (class file version 65.0)"
    assert explain._needs_newer_java([said], tmp_path, []).filename == "zz-newer-java.jar"


def test_the_dashboard_explains_a_failed_start_and_fixes_it(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    mods = d.m.server_dir / "mods"
    mods.mkdir(exist_ok=True)
    (mods / "crash-1.0.jar").write_bytes(b"PK")  # a jar added by hand that stops the server
    c.post("/api/servers/alpha/server/start", {})
    wait_for(lambda: c.get("/api/servers/alpha/status")[1].get("problem"), timeout=30)
    p = c.get("/api/servers/alpha/status")[1]["problem"]
    assert p["kind"] == "start" and p["cause"] == "mod", p
    assert p["actions"] == [{"kind": "disable-jar", "filename": "crash-1.0.jar", "name": "crash-1.0", "label": "Switch crash-1.0 off"}]
    assert c.post("/api/servers/alpha/problem/fix", {"kind": "memory-up"})[0] == 409  # not offered
    status, r, _ = c.post("/api/servers/alpha/problem/fix", {"kind": "disable-jar", "filename": "crash-1.0.jar"})
    assert status == 200 and "switched off" in r["message"]
    assert (mods / "crash-1.0.jar.disabled").exists() and not (mods / "crash-1.0.jar").exists()
    assert c.get("/api/servers/alpha/status")[1]["problem"]["fixed"]
    # it starts now, and a failed start's explanation goes away by itself
    (mods / "crash-1.0.jar.disabled").unlink()  # (the fake server fails on any file named crash*)
    wait_for(lambda: c.get("/api/servers/alpha/status")[1]["job"] is None, timeout=30)
    c.post("/api/servers/alpha/server/start", {})
    wait_for(lambda: c.get("/api/servers/alpha/status")[1]["state"] == "running", timeout=30)
    assert c.get("/api/servers/alpha/status")[1]["problem"] is None
    d.problem = {"kind": "crash", "time": 0, "actions": []}
    assert c.post("/api/servers/alpha/problem/fix", {"kind": "dismiss"})[0] == 200
    assert c.get("/api/servers/alpha/status")[1]["problem"] is None
    # Dismissing is for whoever can restart the server; the fixes need what they change.
    from craft_conductor import access
    operator = access.PRESETS["operator"]
    assert access.allows(operator, "POST", "/api/problem/fix", {"kind": "dismiss"})
    for kind in ("memory-up", "java-auto", "add-mod", "remove-mod", "disable-jar", "eula", "port", "anything"):
        assert not any(access.allows(p, "POST", "/api/problem/fix", {"kind": kind}) for p in access.PRESETS.values()), kind


def test_a_start_that_updates_first_clears_the_old_failed_start(hub_env, monkeypatch):
    """Start installs a mod change first ("updated and started"): the earlier failed start's
    explanation goes, as after a plain start (#188)."""
    import dataclasses
    hub, c = hub_env
    d = hub.get("alpha")
    d.problem = {"kind": "start", "cause": "mod", "time": 0, "actions": []}
    cfg = d.m.config
    monkeypatch.setattr(d.m, "config", dataclasses.replace(cfg, updates=dataclasses.replace(cfg.updates, auto_upgrade=True)))
    monkeypatch.setattr(d, "autostart", False)

    monkeypatch.setattr(d, "check_for_updates", lambda **kw: d.m.start_server())  # (the update leaves it running)
    try:
        assert d.start_server() == "updated and started"
        assert d.problem is None
    finally:
        d.stop_server()
def test_a_file_of_your_own_that_only_runs_on_players_computers(tmp_path):
    """A mod file of your own (not one Craft Conductor manages) reaching for the parts of Minecraft
    only players have: said so, no "check for an update", and offered to players' mods (#189)."""
    mods = tmp_path / "mods"
    mods.mkdir()
    (mods / "controlify-3.5.3.jar").write_bytes(b"PK")
    error = ["java.lang.NoClassDefFoundError: net/minecraft/client/gui/screens/Screen",
             "\tat dev.isxander.controlify.Controlify.init(Controlify.java:3) [controlify-3.5.3.jar:?]"]
    # It can be a mod with blocks and a fault, as one from the list can (#620).
    for kind, header in (("crash", "[12:10:00] [Server thread/ERROR]: Encountered an unexpected exception"), ("start", "[12:00:00] [main/ERROR]: oops"),
                         ("start", "[12:00:00] [main/ERROR]: Failed to start the minecraft server")):
        e = explain.explain([header, *error], tmp_path, [], kind=kind)
        assert e["cause"] == "players-only" and e["title"] == "controlify-3.5.3 stopped the server", e
        assert "can't tell which" in e["words"] and "blocks and items" in e["note"] and "make a backup first" in e["note"]
        assert "switch it on again" in e["actions"][1]["note"]
        assert [a["kind"] for a in e["actions"]] == ["jar-to-players", "disable-jar"]
        assert e["actions"][0]["filename"] == "controlify-3.5.3.jar"


def test_a_fabric_mod_that_only_runs_on_players_computers(tmp_path):
    """Fabric names the mod in its entrypoint error ("provided by 'x'"), not in the stack trace (#231)."""
    import json
    import zipfile
    mods = tmp_path / "mods"
    mods.mkdir()
    with zipfile.ZipFile(mods / "rt-hud-tweaks-1.0.jar", "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"id": "rt_hud_tweaks", "name": "RT HUD Tweaks", "environment": "*"}))
    lines = ["java.lang.RuntimeException: Could not execute entrypoint stage 'main' due to errors, provided by "
             "'rt_hud_tweaks' at 'net.minecraft.client.gui.RtHudTweaks'!",
             "Caused by: net.fabricmc.loader.api.EntrypointException: Exception while loading entries for entrypoint "
             "'main' provided by 'rt_hud_tweaks'",
             "Caused by: java.lang.ClassNotFoundException: net.minecraft.client.gui.RtHudTweaks"]
    e = explain.explain(lines, tmp_path, [], kind="start")
    assert e["cause"] == "players-only" and e["title"] == "RT HUD Tweaks stopped the server", e
    assert [a["kind"] for a in e["actions"]] == ["jar-to-players", "disable-jar"]
    assert e["actions"][0]["filename"] == "rt-hud-tweaks-1.0.jar"


def test_moving_a_file_of_your_own_to_players_mods(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    mods = d.m.server_dir / "mods"
    mods.mkdir(exist_ok=True)
    (mods / "controlify-3.5.3.jar").write_bytes(b"PK")
    d.problem = {"kind": "start", "cause": "players-only", "time": 0,
                 "actions": [{"kind": "jar-to-players", "filename": "controlify-3.5.3.jar", "name": "controlify",
                              "label": "Move controlify to players' mods"}]}
    status, r, _ = c.post("/api/servers/alpha/problem/fix", {"kind": "jar-to-players", "filename": "controlify-3.5.3.jar"})
    assert status == 200 and "friends' download" in r["message"], r
    from craft_conductor.clientpack import local_jars
    assert not (mods / "controlify-3.5.3.jar").exists()
    assert [p.name for p in local_jars(d.m.config)] == ["controlify-3.5.3.jar"]
    assert c.post("/api/servers/alpha/problem/fix", {"kind": "jar-to-players", "filename": "controlify-3.5.3.jar"})[0] == 409
    # Moved by mistake: Manage Friends Mods → Put back on the server (#236)
    status, r, _ = c.post("/api/servers/alpha/client/local/to-server", {"name": "controlify-3.5.3.jar"})
    assert status == 200 and "back on the server" in r["message"], r
    assert (mods / "controlify-3.5.3.jar").read_bytes() == b"PK" and local_jars(d.m.config) == []
    assert c.post("/api/servers/alpha/client/local/to-server", {"name": "controlify-3.5.3.jar"})[0] == 404
    assert c.post("/api/servers/alpha/client/local/to-server", {"name": "../hub.json"})[0] == 404


def test_the_ping_helper_to_blame_offers_stop_showing_ping(tmp_path):
    """Craft Conductor's own ping helper can't be switched off or moved to players' mods (both are refused
    for it): when it is the one to blame, the fix is Stop showing ping (#342)."""
    mods = tmp_path / "mods"
    mods.mkdir()
    (mods / "craft_conductor_ping-fabric-1.0.0.jar").write_bytes(b"PK")
    (mods / "lithium.jar").write_bytes(b"PK")
    lines = ["java.lang.NoSuchMethodError: foo",
             "\tat craft_conductor.ping.PingMod.tick(PingMod.java:3) [craft_conductor_ping-fabric-1.0.0.jar:?]",
             "\tat me.jellysquid.Lithium.x(Lithium.java:3) [lithium.jar:?]"]
    e = explain.explain(lines, tmp_path, [])
    assert e["cause"] == "mod", e
    assert e["actions"] == [{"kind": "ping-off", "filename": "craft_conductor_ping-fabric-1.0.0.jar",
                             "name": "Craft Conductor Ping", "label": "Stop showing ping"},
                            {"kind": "disable-jar", "filename": "lithium.jar", "name": "lithium", "label": "Switch lithium off"}]
    assert "Stop showing ping" in e["words"] and "Removing it" not in e["words"], e["words"]
    # ... and when it reached for the parts of Minecraft only players have (never: it's the server's own)
    lines = ["java.lang.NoClassDefFoundError: net/minecraft/client/gui/screens/Screen",
             "\tat craft_conductor.ping.PingMod.tick(PingMod.java:3) [craft_conductor_ping-fabric-1.0.0.jar:?]"]
    e = explain.explain(lines, tmp_path, [])
    assert [a["kind"] for a in e["actions"]] == ["ping-off"], e


def test_stop_showing_ping_from_what_went_wrong(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    from craft_conductor import access, config as configmod
    configmod.set_value(d.m.config.path, "players", "ping", "true")
    d.m.reload_config()
    assert d.m.config.player_ping
    d.m.mods_dir.mkdir(exist_ok=True)
    (d.m.mods_dir / "craft_conductor_ping-fabric-1.0.0.jar").write_bytes(b"PK")
    d.problem = {"kind": "start", "cause": "mod", "time": 0,
                 "actions": [{"kind": "ping-off", "filename": "craft_conductor_ping-fabric-1.0.0.jar",
                              "name": "Craft Conductor Ping", "label": "Stop showing ping"}]}
    status, r, _ = c.post("/api/servers/alpha/problem/fix", {"kind": "ping-off"})
    assert status == 200 and "next start" in r["message"], r
    assert d.m.config.player_ping is False
    assert c.get("/api/servers/alpha/status")[1]["problem"]["fixed"]
    # the same as the setting: it needs mods.manage
    assert access.PROBLEM_NEEDS["ping-off"] == "mods.manage"
    assert not access.allows(access.PRESETS["operator"], "POST", "/api/problem/fix", {"kind": "ping-off"})


def test_someone_who_may_manage_mods_can_stop_showing_ping(hub_env):
    """Over HTTP, as an invited person: mods.manage may apply the ping-off fix, status.view alone may not (#342)."""
    from craft_conductor import config as configmod
    from test_access import owner_ready
    from test_remote import invite
    hub, c = hub_env
    owner_ready(hub, c)
    d = hub.get("alpha")
    configmod.set_value(d.m.config.path, "players", "ping", "true")
    d.m.reload_config()
    d.m.mods_dir.mkdir(exist_ok=True)
    (d.m.mods_dir / "craft_conductor_ping-fabric-1.0.0.jar").write_bytes(b"PK")
    d.problem = {"kind": "start", "cause": "mod", "time": 0,
                 "actions": [{"kind": "ping-off", "filename": "craft_conductor_ping-fabric-1.0.0.jar",
                              "name": "Craft Conductor Ping", "label": "Stop showing ping"}]}
    viewer, _ = invite(hub, c, "Sam", {"alpha": ["status.view", "server.power"]})
    assert viewer.post("/api/servers/alpha/problem/fix", {"kind": "ping-off"})[0] == 403
    assert d.m.config.player_ping is True
    allowed, _ = invite(hub, c, "Mia", {"alpha": ["status.view", "mods.manage"]})
    status, r, _ = allowed.post("/api/servers/alpha/problem/fix", {"kind": "ping-off"})
    assert status == 200 and "next start" in r["message"], r
    assert d.m.config.player_ping is False


# How each loader names a mod that stopped the server, with Craft Conductor's own (real, shipped) helper in
# the folder: each is the helper, so each offers Stop showing ping (#342).
HELPER_LINES = [
    ("fabric", "mods", "net.fabricmc.loader.impl.FormattedException: java.lang.RuntimeException: Could not execute "
                       "entrypoint stage 'server' due to errors, provided by 'craft_conductor_ping' at "
                       "'craft_conductor.ping.PingMod'!"),
    ("neoforge1.20.5", "mods", "\tFailed to create mod instance. ModID: craft_conductor_ping, class "
                               "craft_conductor.ping.PingNeoForge"),
    ("forge", "mods", "[main/ERROR] [net.minecraftforge.fml.ModLoader/]: Mod craft_conductor_ping has failed to "
                      "load correctly"),
    ("forge1.20.6", "mods", "\tSuspected Mods: Craft Conductor Ping (craft_conductor_ping)"),
    ("paper", "plugins", "[Server thread/ERROR]: Error occurred while enabling craft_conductor_ping v1.0.0 "
                         "(Is it up to date?)"),
    ("paper", "plugins", "[Server thread/ERROR]: Error occurred while enabling CraftConductorPing (Is it up to date?)"),
]


@pytest.mark.parametrize("platform, folder, line", HELPER_LINES)
def test_the_ping_helper_is_known_by_its_mod_id(tmp_path, platform, folder, line):
    """Not only from a stack frame naming its file: by the mod id, plugin name or display name it declares,
    though configs.jars() leaves it out (it has no config files)."""
    import shutil
    from craft_conductor import pinghelper
    jar = next(pinghelper.JARS_DIR.glob(f"craft_conductor_ping-{platform}-*.jar"))
    (tmp_path / folder).mkdir()
    shutil.copyfile(jar, tmp_path / folder / jar.name)
    e = explain.explain(["[Server thread/INFO]: Starting minecraft server", line], tmp_path, [])
    assert e is not None, line
    assert e["actions"] == [{"kind": "ping-off", "filename": jar.name, "name": "Craft Conductor Ping",
                             "label": "Stop showing ping"}], e
    assert e["title"] == "Craft Conductor Ping stopped the server"
    from craft_conductor import configs
    assert jar.name not in [p.name for p in configs.jars(tmp_path)]   # (still no config files of its own)
