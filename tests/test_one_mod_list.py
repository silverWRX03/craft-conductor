"""One mod list (roadmap 43, first part): every mod is on the Server, on Both, or for Players, set
automatically and changeable by hand (sides.set_side); a client-only mod added on the Mods page goes
to Players; a mod that stops the server by reaching for players' parts of Minecraft moves by itself."""

import json

from craft_conductor import config as configmod, packupdate
from craft_conductor.clientpack import PackBuilder
from craft_conductor.config import ModSpec

from test_hub import login
from test_manager import update


def _good(d):
    configmod.append_mod(d.m.config.path, ModSpec("modrinth", "goodmod"))
    d.m.reload_config()
    assert update(d.m).ok
    return next(x for x in d.m.lock.mods if x.name == "Good Mod")


def test_a_mod_set_to_server_stays_out_of_friends_download(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    good = _good(d)
    names = lambda: {x["name"] for x in PackBuilder(d.m).build("mc.example.com")["mods"]}  # noqa: E731
    assert "Good Mod" in names()
    status, r, _ = c.post("/api/servers/alpha/mods/side", {"key": good.key, "side": "server"})
    assert status == 200 and "server only" in r["message"], r
    assert d.m.config.client.skip == [good.key] and "Good Mod" not in names()
    assert good.key in {x.key for x in d.m.check()[0].plan.mods}  # (still on the server)

    status, r, _ = c.post("/api/servers/alpha/mods/side", {"key": good.key, "side": "both"})
    assert status == 200 and d.m.config.client.skip == [] and "Good Mod" in names()
    assert c.post("/api/servers/alpha/mods/side", {"key": good.key, "side": "nowhere"})[0] == 400
    assert c.post("/api/servers/alpha/mods/side", {"key": "../x", "side": "both"})[0] == 400


def test_a_mod_set_back_from_players_shows_its_side_at_once(hub_env):
    """#815: moved to Players and off the server, then set to Both: its row went on saying that it's in players' mods only."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    good = _good(d)
    page = lambda: next((x["reason"] for x in c.get("/api/servers/alpha/mods")[1]["skipped"] if x["key"] == good.key), None)  # noqa: E731
    for side in ("both", "server"):
        assert c.post("/api/servers/alpha/mods/side", {"key": good.key, "side": "players"})[0] == 200
        d.m.reload_config()
        assert update(d.m).ok and good.key not in {x.key for x in d.m.lock.mods}
        assert page() == "Good Mod is in players' mods only (moved off the server)"
        assert c.post("/api/servers/alpha/mods/side", {"key": good.key, "side": side})[0] == 200
        assert page() is None
        assert update(d.m).ok and good.key in {x.key for x in d.m.lock.mods}


def test_a_mod_that_isnt_installed_yet_goes_back_to_both(hub_env):
    """#817: added (friends get it), set to Server, then to Both, all before the next update: friends had lost it, and its row
    went on saying Server."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    configmod.append_mod(d.m.config.path, ModSpec("modrinth", "goodmod", channel="beta"))
    configmod.set_client_mods(d.m.config.path, ["other", "goodmod"], {"goodmod": "beta"})
    d.m.reload_config()
    key = next(x["key"] for x in c.get("/api/servers/alpha/mods")[1]["configured"] if x["name"] == "Good Mod")
    side = lambda x: c.post("/api/servers/alpha/mods/side", {"key": key, "side": x})[0]  # noqa: E731
    assert side("server") == 200 and d.m.config.client.mods == ["other"] and d.m.config.client.channels == {}
    for _ in range(2):
        assert side("both") == 200 and d.m.config.client.mods == ["other", "goodmod"] and d.m.config.client.channels == {"goodmod": "beta"}
    assert d.m.config.client.skip == [] and "Good Mod" in {x["name"] for x in PackBuilder(d.m).build("mc.example.com")["mods"]}
    # (one that's installed is in their download by what the site says of it: it isn't listed for them)
    assert update(d.m).ok and side("server") == 200 and side("both") == 200 and d.m.config.client.mods == ["other"]


def test_skip_in_the_config_is_checked():
    import pytest
    with pytest.raises(configmod.ConfigError):
        configmod._client({"skip": ["sodium"]})
    assert configmod._client({"skip": ["modrinth:AAA", "modrinth:AAA"]}).skip == ["modrinth:AAA"]


def test_a_client_only_mod_added_on_the_mods_page_goes_to_players(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    modrinth.project("MAPM", "minimap", "Mini Map", server_side="unsupported")
    modrinth.version("MAPM", "1.0", ["1.21.1"])
    status, r, _ = c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "minimap"})
    assert status == 200 and r["side"] == "players", r
    cfg = hub.get("alpha").m.config
    assert cfg.client.mods == ["minimap"] and not any(s.id == "minimap" for s in cfg.mods)
    assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "minimap"})[0] == 409


def test_a_mod_that_reaches_for_players_parts_goes_to_players_with_the_button(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    good = _good(d)
    said = ["java.lang.NoClassDefFoundError: net/minecraft/client/Minecraft", f"\tat x.Y(Y.java:1) [{good.filename}:?]"]
    # It stays, after a crash and when it keeps the server from starting, and there's a button (#620).
    for kind, first in (("crash", []), ("start", ["[12:00:00] [main/ERROR]: Failed to start the minecraft server"])):
        d._explain([*first, *said], kind)
        assert d.problem["cause"] == "players-only" and d.problem["title"] == "Good Mod stopped the server", d.problem
        assert "fixed" not in d.problem and d.m.config.client.only == []
        assert d.problem["actions"][0]["label"] == "Move Good Mod to players' mods" and "backup" in d.problem["note"]
    status, r, _ = c.post("/api/servers/alpha/problem/fix", {"kind": "players-only", "filename": good.filename})
    assert status == 200 and d.m.config.client.only == [good.key], r
    assert good.key not in {x.key for x in d.m.check()[0].plan.mods}
    # Any other error has no such button.
    d._explain(["java.lang.NullPointerException", f"\tat x.Y(Y.java:1) [{good.filename}:?]"], "start")
    assert [a["kind"] for a in d.problem["actions"]] == ["remove-mod"]


def test_the_one_mod_list_in_a_real_browser(hub_env, modrinth):
    """Manage Mods in a browser: the server's mod and a players' mod with their sides, the filter, and the
    tag's menu setting Good Mod to Server (optional, like test_ui_browser.py)."""
    import os
    import subprocess
    from pathlib import Path
    import pytest
    if not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")):
        pytest.skip("optional browser verification")
    hub, c = hub_env
    d = hub.get("alpha")
    good = _good(d)
    modrinth.project("MAPM", "minimap", "Mini Map", server_side="unsupported")
    modrinth.version("MAPM", "1.0", ["1.21.1"])
    configmod.set_value(d.m.config.path, "client", "enabled", "true")
    configmod.set_value(d.m.config.path, "client", "mods", '["minimap"]')
    d.m.reload_config()
    # (a mod for players that the server's modpack has from GitHub: the Friends page names it, #590)
    packupdate.state_path(d.m.config.root).write_text(json.dumps({"players": {"mods/hubmod.jar": {
        "url": "https://github.com/someone/hubmod/releases/download/1/hubmod.jar", "sha1": "a" * 40, "server": False}}}))
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_one_mod_list.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert d.m.config.client.skip == [good.key]


def test_a_mod_added_for_both_sides_is_on_both_before_the_update_too(hub_env, modrinth):
    """#380: a mod from the mod browser that runs on both sides goes in friends' mods too; until the
    next update installs it on the server, the friends' download said Players while Manage Mods said Both."""
    hub, c = hub_env
    login(c)
    modrinth.project("XMAP", "xmap", "X Map", server_side="optional")
    modrinth.version("XMAP", "1.0", ["1.21.1"])
    d = hub.get("alpha")
    configmod.set_value(d.m.config.path, "client", "enabled", "true")
    d.m.reload_config()
    status, r, _ = c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "xmap", "name": "X Map"}]})
    assert status == 200 and r["for_players"], r
    sides = lambda: {x["name"]: x["side"] for x in c.get("/api/servers/alpha/client")[1]["pack"]["mods"]}  # noqa: E731
    assert sides() == {"X Map": "both"}   # (not installed yet)
    assert update(d.m).ok
    assert sides() == {"X Map": "both"}


def test_a_mod_set_to_players_is_theirs_on_the_friends_page_too(hub_env, modrinth):
    """The page counted it on Both, for good: it stays on the server's list, and isn't installed there (#821)."""
    hub, c = hub_env
    login(c)
    modrinth.project("XMAP", "xmap", "X Map", server_side="optional")
    modrinth.version("XMAP", "1.0", ["1.21.1"])
    d = hub.get("alpha")
    configmod.set_value(d.m.config.path, "client", "enabled", "true")
    d.m.reload_config()
    assert c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "xmap", "name": "X Map"}]})[0] == 200
    assert update(d.m).ok
    sides = lambda: {x["name"]: x["side"] for x in c.get("/api/servers/alpha/client")[1]["pack"]["mods"]}  # noqa: E731
    assert sides() == {"X Map": "both"}
    key = next(x.key for x in d.m.lock.mods if x.name == "X Map")
    status, r, _ = c.post("/api/servers/alpha/mods/side", {"key": key, "name": "X Map", "side": "players"})
    assert status == 200, r
    assert sides() == {"X Map": "client"}
    assert update(d.m).ok and sides() == {"X Map": "client"}


def test_a_players_mod_set_to_both_in_a_real_browser(hub_env, modrinth):
    """#627: friends lost a Players mod when it was set to Both, until the server had installed it
    (optional, like test_ui_browser.py)."""
    import os
    import subprocess
    from pathlib import Path
    import pytest
    if not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")):
        pytest.skip("optional browser verification")
    hub, c = hub_env
    d = hub.get("alpha")
    _good(d)
    for pid, slug, name in (("MAPM", "minimap", "Mini Map"), ("TIPS", "tooltips", "Tool Tips")):
        modrinth.project(pid, slug, name)
        modrinth.version(pid, "1.0", ["1.21.1"])
    configmod.set_value(d.m.config.path, "client", "enabled", "true")
    configmod.set_client_mods(d.m.config.path, ["minimap", "tooltips"], {})
    d.m.reload_config()
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_players_to_both.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    assert d.m.config.client.mods == ["minimap"] and d.m.config.client.kept == ["minimap"]


def test_two_mods_moved_at_once_in_a_real_browser(hub_env, modrinth):
    """#746: the page shows both changes, also when what it asked after the first one is answered last (optional, as above)."""
    import os
    import subprocess
    from pathlib import Path
    import pytest
    if not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")):
        pytest.skip("optional browser verification")
    hub, c = hub_env
    d = hub.get("alpha")
    _good(d)
    modrinth.project("SOME", "somemod", "Some Mod")
    modrinth.version("SOME", "1.0", ["1.21.1"])
    configmod.append_mod(d.m.config.path, ModSpec("modrinth", "somemod"))
    configmod.set_value(d.m.config.path, "client", "enabled", "true")
    d.m.reload_config()
    assert update(d.m).ok
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_two_sides_at_once.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(d.m.config.client.only) == ["modrinth:AAA", "modrinth:SOME"]
