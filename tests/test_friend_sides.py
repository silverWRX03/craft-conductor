"""Friends' mods land on the right side: client-only mods stay with players, mods that run on both
sides are also the server's own (with what they need), and a friend's own search shows only mods
that run on their computer alone."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import friendextras, join, joinui
from craft_conductor.browse import Browser, side_facets
from craft_conductor.mods.modrinth import API

from test_friends import pack
from test_hub import login
from test_manager import update
from test_web import Client


def record_searches(http):
    seen = []
    http.json[f"{API}/search"] = lambda params: seen.append(json.loads(params["facets"])) or {"total_hits": 0, "hits": []}
    return seen


# ------------------------------------------------------------ the friend's own search
def test_a_friends_mod_search_shows_only_client_side_only_mods(http):
    seen = record_searches(http)
    friendextras.search(http, "mod", "map", pack())
    facets = seen[-1]
    assert ["project_type:mod"] in facets and ["versions:1.21.1"] in facets
    assert ["client_side:required", "client_side:optional"] in facets   # side=client ...
    assert ["server_side:unsupported"] in facets                        # ... env=only: nothing the server runs too
    # The very same filter as the owner's mod browser for players.
    assert side_facets("client", "only") == [["client_side:required", "client_side:optional"], ["server_side:unsupported"]]
    Browser(http).search("modrinth", "mod", "map", loader="fabric", side="client", env="only")
    assert all(f in seen[-1] for f in side_facets("client", "only"))


def test_a_friends_search_says_where_the_next_page_starts(http):
    """The friend's More mods keeps scrolling to the real end, like the owner's mod browser."""
    from test_browse import fake_search
    seen = []
    http.json[f"{API}/search"] = fake_search(30, seen)
    first = friendextras.search(http, "resourcepack", "", pack())
    assert len(first["results"]) == 20 and first["next"] == 20 and first["total"] == 30
    last = friendextras.search(http, "resourcepack", "", pack(), offset=20)
    assert len(last["results"]) == 10 and last["next"] is None
    friendextras.search(http, "resourcepack", "", pack(), offset=50_000)
    assert seen == [0, 20, 9_980]  # (no deeper than Modrinth's search goes)


def test_modpacks_resource_packs_and_shaders_keep_their_own_filters(http):
    seen = record_searches(http)
    for kind, project_type in (("resourcepack", "resourcepack"), ("shader", "shader")):
        friendextras.search(http, kind, "x", pack())
        facets = seen[-1]
        assert [f"project_type:{project_type}"] in facets
        assert not any(f.startswith(("client_side", "server_side")) for group in facets for f in group), (kind, facets)
    # The owner's browser: modpacks have no environment narrowing; mods do.
    Browser(http).search("modrinth", "modpack", "x", loader="fabric", side="client", env="only")
    assert ["server_side:unsupported"] not in seen[-1]
    Browser(http).search("modrinth", "mod", "x", loader="fabric", side="client", env="both")
    assert ["server_side:required", "server_side:optional"] in seen[-1]
    Browser(http).search("modrinth", "mod", "x", loader="fabric", side="server", env="only")
    assert ["client_side:unsupported"] in seen[-1]


def test_the_friends_page_asks_for_client_side_only_mods(tmp_path, http):
    seen = record_searches(http)
    http.json["https://mc.example.com:8766/join/" + "C" * 24 + "/pack.json"] = pack(name="Weekend Server")
    ui = joinui.JoinUI(join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http,
                       prism_dir=tmp_path / "prism", out_dir=tmp_path)
    url = ui.start()
    try:
        c = Client(url.rstrip("/"))
        c.get("/api/info")
        assert c.get("/api/extras/search?kind=mod&q=map")[0] == 200
        assert ["server_side:unsupported"] in seen[-1]
        assert c.get("/api/extras/search?kind=shader&q=bsl")[0] == 200
        assert ["server_side:unsupported"] not in seen[-1]
    finally:
        ui.stop()


# --------------------------------------------------------------- the owner's side
def publish(modrinth):
    modrinth.project("MAPM", "minimap", "Mini Map", server_side="unsupported")          # players only
    modrinth.version("MAPM", "2.0", ["1.21.1"])
    modrinth.project("LIB", "recipe-lib", "Recipe Library", client_side="required", server_side="required")
    modrinth.version("LIB", "1.0", ["1.21.1"])
    modrinth.project("REC", "recipes", "Recipe Viewer", client_side="required", server_side="optional")  # both sides
    modrinth.version("REC", "3.0", ["1.21.1"], deps=["LIB"])
    modrinth.project("OLD", "oldmod", "Old Mod", client_side="required", server_side="required")        # no build for 1.21.1
    modrinth.version("OLD", "1.0", ["1.20.1"])


def listed(hub):
    m = hub.get("alpha").m
    m.reload_config()
    return {(s.id, s.required) for s in m.config.mods}


def test_a_mod_for_players_that_runs_on_both_sides_is_added_to_the_server_too(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    base = "/api/servers/alpha/client"
    # A client-only mod stays with the players.
    r = c.post(base, {"mods": ["minimap"]})[1]
    assert r["also_on_server"] == [] and r["server_skipped"] == [] and r["mods_on_server"] == []
    assert "minimap" not in {i for i, _ in listed(hub)}
    # A mod that runs on both is also one of the server's mods, with its required library.
    r = c.post(base, {"mods": ["minimap", "recipes"]})[1]
    assert r["also_on_server"] == [{"name": "Recipe Viewer", "deps": ["Recipe Library"]}]
    assert r["mods"] == ["minimap", "recipes"] and r["mods_on_server"] == ["recipes"]
    assert listed(hub) == {("recipes", False)}  # (the server only optionally supports it: it never holds an update)
    # The library is resolved the way any server mod's needs are: it's installed with it, as its dependency.
    m = hub.get("alpha").m
    assert update(m).ok
    assert {(x.name, x.dependency_of) for x in m.lock.mods if x.name != "Fabric API"} == {
        ("Recipe Viewer", None), ("Recipe Library", "modrinth:REC")}
    # Players still get all of it: the server's mods, and the client-only one.
    from craft_conductor.clientpack import PackBuilder
    sides = {x["name"]: x["side"] for x in PackBuilder(m).build("mc.example.com")["mods"]}
    assert sides["Recipe Viewer"] == "both" and sides["Recipe Library"] == "both" and sides["Mini Map"] == "client"
    # Saving the same list again adds nothing more.
    r = c.post(base, {"mods": ["minimap", "recipes"]})[1]
    assert r["also_on_server"] == [] and listed(hub) == {("recipes", False)}
    # Other settings don't mention it.
    assert "also_on_server" not in c.post(base, {"memory_gb": 5})[1]


def test_a_mod_the_server_requires_is_added_as_required(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    modrinth.project("MST", "must-have", "Must Have", client_side="required", server_side="required")
    modrinth.version("MST", "1.0", ["1.21.1"])
    assert c.post("/api/servers/alpha/client", {"mods": ["must-have"]})[1]["also_on_server"] == [{"name": "Must Have", "deps": []}]
    assert listed(hub) == {("must-have", True)}


def test_a_mod_the_server_already_has_is_not_added_twice(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    assert c.post("/api/servers/alpha/mods/add", {"id": "recipes"})[0] == 200
    r = c.post("/api/servers/alpha/client", {"mods": ["recipes"]})[1]
    assert r["also_on_server"] == [] and r["mods_on_server"] == ["recipes"]
    assert [i for i, _ in listed(hub)] == ["recipes"]


def test_a_both_sides_mod_the_server_cant_run_is_said_so_and_players_still_get_it(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    r = c.post("/api/servers/alpha/client", {"mods": ["oldmod"]})[1]
    assert r["mods"] == ["oldmod"] and r["also_on_server"] == []
    assert [x["name"] for x in r["server_skipped"]] == ["Old Mod"]
    assert "no Fabric build for Minecraft 1.21.1" in r["server_skipped"][0]["reason"]
    assert listed(hub) == set()


def test_removing_a_mod_from_the_players_asks_about_the_server_too(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    base = "/api/servers/alpha/client"
    c.post(base, {"mods": ["minimap", "recipes"]})
    # Taken off the players' list alone: it stays one of the server's mods.
    r = c.post(base, {"mods": ["minimap"]})[1]
    assert r["mods"] == ["minimap"] and r["mods_on_server"] == []
    assert listed(hub) == {("recipes", False)}
    # "Remove it from the server too": gone from craft-conductor.toml.
    c.post(base, {"mods": ["minimap", "recipes"]})
    r = c.post(base, {"mods": ["minimap"], "remove_from_server": ["recipes"]})[1]
    assert listed(hub) == set() and r["mods"] == ["minimap"]
    # A mod still on the players' list isn't removed from the server by it, and nothing else is touched.
    c.post("/api/servers/alpha/mods/add", {"id": "recipes"})
    c.post(base, {"mods": ["recipes"]})
    c.post(base, {"mods": ["recipes"], "remove_from_server": ["recipes", "minimap", "never-heard-of-it"]})
    assert [i for i, _ in listed(hub)] == ["recipes"]
    for bad in ("recipes", ["../x"], [3]):
        assert c.post(base, {"mods": [], "remove_from_server": bad})[0] == 400
    assert [i for i, _ in listed(hub)] == ["recipes"]


def test_plain_minecraft_and_plugin_servers_add_nothing(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    m.loader.mod_loaders = ()  # (a server type that runs no mods)
    assert c.post("/api/servers/alpha/client", {"mods": ["recipes"]})[1]["also_on_server"] == []
    assert listed(hub) == set()


def players(hub):
    m = hub.get("alpha").m
    m.reload_config()
    return m.config.client.mods


def test_a_server_mod_that_runs_on_both_sides_goes_in_friends_mods_too(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    modrinth.project("SRV", "server-tool", "Server Tool", client_side="unsupported", server_side="required")
    modrinth.version("SRV", "1.0", ["1.21.1"])
    many = "/api/servers/alpha/mods/add-many"
    # A server-only mod stays on the server.
    r = c.post(many, {"mods": [{"source": "modrinth", "id": "server-tool"}]})[1]
    assert r["added"] == ["Server Tool"] and "for_players" not in r and players(hub) == []
    # One that runs on both sides goes in friends' mods too: as craft-conductor.toml names it, with the
    # mods it needs that run on both sides (by project id). Friends' download starts on now.
    r = c.post(many, {"mods": [{"source": "modrinth", "id": "recipes"}]})[1]
    assert r["for_players"] == [{"name": "Recipe Viewer", "deps": ["Recipe Library"]}] and r["friends_on"] is True
    assert players(hub) == ["recipes", "LIB"]
    # Each list knows the other has them: removing it from the server asks about both.
    m = hub.get("alpha").m
    assert update(m).ok
    configured = {x["id"]: x for x in c.get("/api/servers/alpha/mods")[1]["configured"]}
    assert configured["recipes"]["for_players"] == "recipes" and configured["server-tool"]["for_players"] is None
    assert [d["for_players"] for d in configured["recipes"]["deps"]] == ["LIB"]
    assert c.get("/api/servers/alpha/mods")[1]["players_mods"] == ["recipes", "LIB"]
    # (and the other way: the Friends page asks about the server for the mod itself)
    assert c.get("/api/servers/alpha/client")[1]["mods_on_server"] == ["recipes"]


def test_removing_it_from_friends_and_the_server_names_the_mods_it_needed_that_friends_have(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "recipes"}]})
    assert update(hub.get("alpha").m).ok
    base = "/api/servers/alpha/client"
    r = c.post(base, {"mods": ["LIB"]})[1]  # (taken off the players' list alone: nothing to ask yet)
    assert "players_deps" not in r
    r = c.post(base, {"mods": ["LIB"], "remove_from_server": ["recipes"]})[1]
    assert r["players_deps"] == [{"id": "LIB", "name": "Recipe Library"}] and listed(hub) == set()
    # A library another server mod still needs isn't offered.
    modrinth.project("TWO", "second", "Second Viewer", client_side="required", server_side="optional")
    modrinth.version("TWO", "1.0", ["1.21.1"], deps=["LIB"])
    c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "recipes"}, {"source": "modrinth", "id": "second"}]})
    assert update(hub.get("alpha").m).ok
    r = c.post(base, {"mods": ["LIB", "second"], "remove_from_server": ["recipes"]})[1]
    assert r["players_deps"] == []


def test_removing_it_before_the_next_update_names_it_and_the_mods_that_came_with_it(hub_env, modrinth):
    """Recipe Viewer went in friends' mods with Recipe Library; removed from the server before the next
    update (nothing installed yet, so Manage Mods didn't know what it needs), the question named it by its
    slug and left Recipe Library out (#142). Manage Mods names it, and removing it says what came with it."""
    hub, c = hub_env
    login(c)
    publish(modrinth)
    c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "recipes"}]})
    assert players(hub) == ["recipes", "LIB"]
    configured = {x["id"]: x for x in c.get("/api/servers/alpha/mods")[1]["configured"]}
    assert configured["recipes"]["name"] == "Recipe Viewer" and configured["recipes"]["for_players"] == "recipes"
    assert configured["recipes"]["deps"] == []  # (not installed: not known yet)
    status, r, _ = c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "recipes"})
    assert status == 200 and r["players_deps"] == [{"key": "modrinth:LIB", "name": "Recipe Library", "for_players": "LIB"}], r
    assert players(hub) == ["recipes", "LIB"]  # (friends' mods: the page asks first)
    # An installed mod's: the page knows them already (configured deps), so nothing more is said.
    c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "recipes"}]})
    assert update(hub.get("alpha").m).ok
    r = c.post("/api/servers/alpha/mods/remove", {"source": "modrinth", "id": "recipes"})[1]
    assert r == {"ok": True}


def test_a_mod_already_in_friends_mods_isnt_added_again(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    c.post("/api/servers/alpha/client", {"mods": ["recipe-lib"]})  # (the library, by its slug)
    hub.get("alpha").m.reload_config()
    r = c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "recipes"}]})[1]
    assert r["for_players"] == [{"name": "Recipe Viewer", "deps": []}]
    assert players(hub) == ["recipe-lib", "recipes"]


def test_plain_minecraft_and_plugin_servers_put_nothing_in_friends_mods(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    m.loader.mods_folder = "plugins"  # (a server type for plugins: players join with plain Minecraft)
    r = c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "recipes"}]})[1]
    assert r["added"] == ["Recipe Viewer"] and "for_players" not in r and players(hub) == []


def test_the_mod_browser_leaves_out_mods_already_added(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    c.post("/api/servers/alpha/client", {"mods": ["minimap"]})
    c.post("/api/servers/alpha/mods/add", {"id": "recipes"})
    assert update(hub.get("alpha").m).ok
    keys = set(c.get("/api/servers/alpha/browse/added")[1]["keys"])
    # The server's mods as listed and as installed (with what they need), and friends' mods.
    assert {"modrinth:recipes", "modrinth:REC", "modrinth:LIB", "modrinth:minimap"} <= keys
    assert "modrinth:OLD" not in keys


def test_a_name_from_modrinth_is_never_written_to_the_config_unchecked(hub_env, http, modrinth):
    """A slug is the site's answer (and can hold quote marks): only a plain name goes into craft-conductor.toml."""
    hub, c = hub_env
    login(c)
    modrinth.project("QUO", 'odd"slug\nid = "x', "Odd Mod", client_side="required", server_side="required")
    modrinth.version("QUO", "1.0", ["1.21.1"])
    base = "/api/servers/alpha"
    # (found by its id, as a slug can't be asked for) it's written under its id, which is plain
    http.json["https://api.modrinth.com/v2/project/oddmod"] = http.json["https://api.modrinth.com/v2/project/QUO"]
    assert c.post(f"{base}/mods/add", {"id": "oddmod"})[0] == 200
    text = hub.get("alpha").m.config.path.read_text()
    assert 'id = "QUO"' in text and "odd\"slug" not in text
    # With no plain name at all, it's refused.
    modrinth.project("w!rd", 'odd"slug', "Weird Mod", client_side="required", server_side="required")
    modrinth.version("w!rd", "1.0", ["1.21.1"])
    http.json["https://api.modrinth.com/v2/project/weirdmod"] = http.json["https://api.modrinth.com/v2/project/w!rd"]
    status, r, _ = c.post(f"{base}/mods/add", {"id": "weirdmod"})
    assert status == 400 and "isn't safe to save" in r["error"]
    assert "w!rd" not in hub.get("alpha").m.config.path.read_text()


@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                    reason="optional browser verification")
def test_removing_it_before_the_next_update_in_a_real_browser(hub_env, modrinth):
    """#142 on the Mods page: the question names the mod and the library that came with it."""
    hub, c = hub_env
    login(c)
    publish(modrinth)
    c.post("/api/servers/alpha/mods/add-many", {"mods": [{"source": "modrinth", "id": "recipes"}]})
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_mods_remove_friends.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_beta_picked_for_players_is_a_beta_on_the_server_too(hub_env, modrinth):
    """Simple Voice Chat (beta only for this Minecraft), added for players with Show beta builds: its
    early builds hold for the server's copy and the friends' download too (#165)."""
    hub, c = hub_env
    login(c)
    publish(modrinth)
    modrinth.project("SVC", "voicechat", "Simple Voice Chat", client_side="required", server_side="required")
    modrinth.version("SVC", "2.6.0-beta", ["1.21.1"], version_type="beta")
    r = c.post("/api/servers/alpha/client", {"mods": ["voicechat"], "channels": {"voicechat": "beta"}})[1]
    assert r["also_on_server"] == [{"name": "Simple Voice Chat", "deps": []}] and r["server_skipped"] == [], r
    m = hub.get("alpha").m
    m.reload_config()
    assert m.config.client.channels == {"voicechat": "beta"}
    assert next(s for s in m.config.mods if s.id == "voicechat").channel == "beta"
    from craft_conductor.clientpack import PackBuilder
    pack = PackBuilder(m).build("mc.example.com")
    assert not any(x["name"] == "voicechat" for x in pack["skipped"]), pack["skipped"]
    assert c.post("/api/servers/alpha/client", {"mods": [], "channels": {"voicechat": "nightly"}})[0] == 400
    # Taken off the players' list: its channel goes too.
    c.post("/api/servers/alpha/client", {"mods": []})
    m.reload_config()
    assert m.config.client.channels == {}
