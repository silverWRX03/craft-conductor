"""A mod picked with Show beta/alpha builds keeps that choice wherever it goes on the players' list (#585):
friends get it, and nothing is said to be left out that they get."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from craft_conductor import config as configmod, modsets, setup as setupmod
from craft_conductor.clientpack import PackBuilder
from craft_conductor.config import ModSpec
from craft_conductor.sides import set_side

from test_hub import login
from test_manager import manager, update

ALPHA = "/api/servers/alpha"


def publish(modrinth):
    """Mods with only beta builds for 1.21.1: one for both sides, one only players run, and a library."""
    modrinth.project("SVCP", "voicechat", "Simple Voice Chat")
    modrinth.version("SVCP", "2.6-beta", ["1.21.1"], version_type="beta")
    modrinth.project("ADVP", "advancements", "Better Advancements", server_side="unsupported")
    modrinth.version("ADVP", "0.4-beta", ["1.21.1"], version_type="beta")
    modrinth.project("BLIB", "beta-lib", "Beta Library")
    modrinth.version("BLIB", "1.0-beta", ["1.21.1"], version_type="beta")
    modrinth.project("RECP", "recipes", "Recipe Viewer")
    modrinth.version("RECP", "3.0-beta", ["1.21.1"], deps=["BLIB"], version_type="beta")


def friends_get(m) -> tuple[dict, list]:
    """What friends' download holds (name -> side), and what it says is left out."""
    m.reload_config()
    pack = PackBuilder(m).build("mc.example.com")
    return {x["name"]: x["side"] for x in pack["mods"]}, pack["skipped"]


def client(m):
    return configmod.load(m.config.root).client


def players(cfg, mods, channels=None):
    """The players' list as written in craft-conductor.toml (``channels`` left out: as 0.31.4 left it)."""
    configmod.set_value(cfg.path, "client", "mods", json.dumps(mods))
    if channels is not None:
        configmod.set_value(cfg.path, "client", "channels", configmod.channels_table(channels))


# ------------------------------------------------- A: added to the server, so for friends too
def test_a_beta_added_to_a_server_is_a_beta_for_friends_too(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    r = c.post(f"{ALPHA}/mods/add-many", {"mods": [{"source": "modrinth", "id": "voicechat", "channel": "beta"},
                                                   {"source": "modrinth", "id": "recipes", "channel": "beta"}]})[1]
    assert r["added"] == ["Simple Voice Chat", "Recipe Viewer"] and r["skipped"] == [], r
    m = hub.get("alpha").m
    # (the library Recipe Viewer needs only has beta builds too: it came along with that choice)
    assert client(m).mods == ["voicechat", "recipes", "BLIB"]
    assert client(m).channels == {"voicechat": "beta", "recipes": "beta", "BLIB": "beta"}
    everything = {"Simple Voice Chat": "both", "Recipe Viewer": "both"}
    got, left_out = friends_get(m)  # (before they're installed on the server)
    assert everything.items() <= got.items() and "Beta Library" in got and left_out == []
    assert update(m).ok
    got, left_out = friends_get(m)
    assert {**everything, "Beta Library": "both"}.items() <= got.items() and left_out == []
    # A mod with a release build has no such choice to keep.
    modrinth.project("PLN", "plain", "Plain Mod")
    modrinth.version("PLN", "1.0", ["1.21.1"])
    c.post(f"{ALPHA}/mods/add-many", {"mods": [{"source": "modrinth", "id": "plain"}]})
    assert "plain" in client(m).mods and "plain" not in client(m).channels


def test_a_beta_already_on_the_players_list_gets_the_choice_when_its_added_to_the_server(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    players(m.config, ["SVCP"])  # (listed by its id)
    m.reload_config()
    r = c.post(f"{ALPHA}/mods/add-many", {"mods": [{"source": "modrinth", "id": "voicechat", "channel": "beta"}]})[1]
    assert r["added"] == ["Simple Voice Chat"] and "for_players" not in r  # (nothing new on the players' list to tell)
    assert client(m).mods == ["SVCP"] and client(m).channels == {"SVCP": "beta"}


def test_a_mod_friends_get_from_the_server_is_never_said_to_be_left_out(make_config, http, modrinth):
    """Installed on the server, so friends get that very file, whatever its mod site says now."""
    publish(modrinth)
    modrinth.project("OLDP", "oldie", "Old Mod")
    modrinth.version("OLDP", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "oldie"), ModSpec("modrinth", "SVCP", channel="beta")])
    players(cfg, ["OLDP", "voicechat", "advancements"])  # (each by its other name than the server's list has)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    modrinth.versions["OLDP"].clear()  # (taken off Modrinth since)
    modrinth._publish("OLDP")
    got, left_out = friends_get(m)
    assert got == {"Old Mod": "both", "Simple Voice Chat": "both"}
    assert [x["name"] for x in left_out] == ["advancements"]  # (this one they really don't get: still said)


def test_a_mod_the_server_has_from_the_other_site_isnt_left_out_either(make_config, http, modrinth):
    """Picked on Modrinth, which has no build for this Minecraft: the server has CurseForge's, and so do friends."""
    from test_sides import serve_curseforge
    modrinth.project("APPL", "appleskin", "AppleSkin")
    modrinth.version("APPL", "1.0", ["1.20.1"])
    serve_curseforge(http, {"appleskin": (248787, "AppleSkin")})
    cfg = make_config([ModSpec("modrinth", "appleskin")])
    players(cfg, ["appleskin"])
    m = keyed(manager(configmod.load(cfg.root), http, ["1.21.1"]), http)
    assert update(m).ok and [x.key for x in m.lock.mods] == ["curseforge:248787"]
    pack = PackBuilder(m).build("mc.example.com")
    assert [x["project"] for x in pack["mods"]] == ["curseforge:248787"] and pack["skipped"] == []


# ------------------------------------------------- B1: moved to Players
def test_a_beta_moved_to_players_stays_a_beta(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    for slug in ("voicechat", "recipes"):
        configmod.append_mod(m.config.path, ModSpec("modrinth", slug, channel="beta"))
    players(m.config, ["voicechat"])  # (one is on the players' list already, by its slug and without the choice)
    m.reload_config()
    assert update(m).ok
    for key in ("modrinth:SVCP", "modrinth:RECP", "modrinth:BLIB"):
        status, r, _ = c.post(f"{ALPHA}/mods/side", {"key": key, "side": "players"})
        assert status == 200, r
    # (one that wasn't listed is listed by its project id; a library takes the choice of the mod it came with)
    assert client(m).mods == ["voicechat", "RECP", "BLIB"]
    assert client(m).channels == {"voicechat": "beta", "RECP": "beta", "BLIB": "beta"}
    assert update(m).ok
    assert [x.name for x in m.lock.mods] == ["Fabric API"] or m.lock.mods == []
    got, left_out = friends_get(m)
    assert {"Simple Voice Chat", "Recipe Viewer", "Beta Library"} <= set(got)
    assert left_out == []
    # Set to Server: off the players' list, and so is its choice.
    c.post(f"{ALPHA}/mods/side", {"key": "modrinth:SVCP", "side": "server"})
    assert client(m).mods == ["RECP", "BLIB"] and client(m).channels == {"RECP": "beta", "BLIB": "beta"}
    assert next(s for s in m.config.mods if s.id == "voicechat").channel == "beta"  # (the server's own stays)


def test_a_release_moved_to_players_gets_no_early_builds(make_config, http, modrinth):
    modrinth.project("PLN", "plain", "Plain Mod")
    modrinth.version("PLN", "1.0", ["1.21.1"])
    modrinth.version("PLN", "1.1-beta", ["1.21.1"], version_type="beta")
    m = manager(make_config([ModSpec("modrinth", "plain")]), http, ["1.21.1"])
    assert update(m).ok
    set_side(m, "modrinth:PLN", "players")
    assert client(m).mods == ["PLN"] and client(m).channels == {}
    assert "channels" not in configmod.read_text(m.config.path).split("[client]")[1]
    assert [x["version"] for x in PackBuilder(m).build("x")["mods"]] == ["1.0"]


def keyed(m, http):
    """The server with a (made-up) CurseForge key."""
    from craft_conductor.mods import providers_for
    m.config.curseforge_api_key = "test-key"
    m.providers = providers_for(m.config, http)
    return m


def test_a_curseforge_beta_moved_to_players_stays_a_beta(make_config, http, modrinth):
    from craft_conductor.mods.curseforge import API as CURSEFORGE
    from test_sides import serve_curseforge
    serve_curseforge(http, {"fancymod": (555, "Fancy Mod"), "fancylib": (556, "Fancy Library")})
    for pid, needs in ((555, [{"modId": 556, "relationType": 3}]), (556, [])):  # (both beta, one needs the other)
        http.json[f"{CURSEFORGE}/mods/{pid}/files"]["data"][0].update(releaseType=2, dependencies=needs)
    m = keyed(manager(make_config([ModSpec("curseforge", "fancymod", channel="beta")]), http, ["1.21.1"]), http)
    assert update(m).ok
    set_side(m, "curseforge:555", "players")
    keyed(m, http)
    assert client(m).mods == ["curseforge:555"] and client(m).channels == {"curseforge:555": "beta"}
    assert update(m).ok and m.lock.mods == []
    pack = PackBuilder(m).build("x")
    assert [x["name"] for x in pack["mods"]] == ["Fancy Mod", "Fancy Library"] and pack["skipped"] == []


def test_a_list_that_lost_the_choice_before_takes_it_from_the_servers_mods(make_config, http, modrinth):
    """Moved to Players with 0.31.4: craft-conductor.toml still has the choice with the server's mods."""
    publish(modrinth)
    cfg = make_config([ModSpec("modrinth", "voicechat", channel="beta"), ModSpec("modrinth", "recipes", channel="beta")])
    players(cfg, ["voicechat", "RECP"])
    configmod.set_value(cfg.path, "client", "only", '["modrinth:SVCP", "modrinth:RECP"]')
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok and m.lock.mods == []
    got, left_out = friends_get(m)
    assert set(got) == {"Simple Voice Chat", "Recipe Viewer", "Beta Library"} and left_out == []


# ------------------------------------------------- B2: a new server
def test_a_new_servers_players_mods_keep_the_choice(tmp_path):
    body = {"loader": "fabric", "accept_eula": True, "mods": ["voicechat"], "client_mods": ["voicechat", "advancements", "minimap"],
            "mod_channels": {"voicechat": "beta", "advancements": "alpha", "never-picked": "beta"}}
    cfg = setupmod.configure(tmp_path / "srv", setupmod.SetupSpec.from_dict(body))
    assert cfg.client.mods == ["voicechat", "advancements", "minimap"]
    assert cfg.client.channels == {"voicechat": "beta", "advancements": "alpha"}
    assert {s.id: s.channel for s in cfg.mods} == {"fabric-api": None, "voicechat": "beta"}
    # None picked with early builds: nothing is written about them.
    cfg = setupmod.configure(tmp_path / "plain", setupmod.SetupSpec.from_dict({**body, "mod_channels": {}}))
    assert cfg.client.channels == {} and "channels" not in configmod.read_text(cfg.path).split("[client]")[1]


@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                    reason="optional browser verification")
def test_the_setup_page_sends_the_players_choice_in_a_real_browser(hub_env, modrinth, http):
    """The setup page, clicked through: beta-only mods ticked in the mod browser (one for both sides, one only
    players run); what the page checks, and what Create my server sends, has the choice for each."""
    from craft_conductor.mods.modrinth import API
    hub, c = hub_env
    publish(modrinth)
    http.json[f"{API}/search"] = {"total_hits": 3, "hits": [
        {"project_id": pid, "slug": slug, "title": name, "description": "", "downloads": 1, "versions": ["1.21.1"],
         "client_side": "required", "server_side": server}
        for pid, slug, name, server in (("SVCP", "voicechat", "Simple Voice Chat", "required"), ("RECP", "recipes", "Recipe Viewer", "required"),
                                        ("ADVP", "advancements", "Better Advancements", "unsupported"))]}
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_setup_players_beta.cjs")), c.base],
                            capture_output=True, text=True, encoding="utf-8", timeout=300,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0, result.stdout + result.stderr
    sent = json.loads(result.stdout.strip().splitlines()[-1])
    for body in (sent["check"], sent["create"]):
        assert set(body["client_mods"]) == {"voicechat", "recipes", "beta-lib", "advancements"}, body
        assert body["mod_channels"] == {"voicechat": "beta", "recipes": "beta", "beta-lib": "beta", "advancements": "beta"}, body
        assert "advancements" not in body["mods"] + body["optional_mods"], body
    # A mod that stopped the test start, moved to players' mods from the setup page: its choice goes along.
    assert "voicechat" not in sent["moved"]["mods"] and "voicechat" in sent["moved"]["client_mods"]
    assert sent["moved"]["mod_channels"]["voicechat"] == "beta"
    # Left out: friends don't get it either (it was in their mods too, as it runs on both sides).
    assert "recipes" not in sent["left"]["mods"] + sent["left"]["client_mods"], sent["left"]


# ------------------------------------------------- B3: saved mod lists
def test_a_saved_list_keeps_the_players_choice(make_config, http, modrinth):
    publish(modrinth)
    cfg = make_config([])
    players(cfg, ["advancements", "voicechat"], {"advancements": "beta"})
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    entry = modsets.save(m.config, "With betas")
    players(m.config, ["voicechat"], {"voicechat": "alpha"})
    m.reload_config()
    modsets.restore(m.config, "With betas")
    assert client(m).mods == ["advancements", "voicechat"] and client(m).channels == {"advancements": "beta"}
    got, left_out = friends_get(m)
    assert got == {"Better Advancements": "client"} and [x["name"] for x in left_out] == ["voicechat"]
    # The list it had was kept, with its choice; and a downloaded list has it as well.
    modsets.restore(m.config, "Before With betas")
    assert client(m).mods == ["voicechat"] and client(m).channels == {"voicechat": "alpha"}
    copy = modsets.add(m.config, {**json.loads(json.dumps(entry)), "name": "From a friend"})
    assert copy["client_channels"] == {"advancements": "beta"}


def test_a_list_saved_before_the_choice_was_kept_still_works(make_config):
    """A list from 0.31.4 or older doesn't say: a mod on the players' list now keeps the choice it has."""
    cfg = make_config([])
    players(cfg, ["advancements", "gone"], {"advancements": "beta", "gone": "beta"})
    cfg = configmod.load(cfg.root)
    old = {"name": "Old", "mods": [], "client_mods": ["advancements", "minimap"]}
    modsets.add(cfg, old)
    modsets.restore(cfg, "Old")
    assert client(cfg_holder(cfg)).mods == ["advancements", "minimap"]
    assert client(cfg_holder(cfg)).channels == {"advancements": "beta"}
    # One from a file someone shared is checked: only mods on its list, only beta or alpha.
    entry = modsets.check({**old, "client_channels": {"advancements": "nightly", "minimap": "alpha", "x\"]": "beta", "other": "beta"}})
    assert entry["client_channels"] == {"minimap": "alpha"}
    with pytest.raises(modsets.ModSetError):
        modsets.check({**old, "client_channels": ["advancements"]})


def cfg_holder(cfg):
    from types import SimpleNamespace
    return SimpleNamespace(config=cfg)


# ------------------------------------------------- the download itself
def test_a_changed_choice_shows_at_once(make_config, http, modrinth):
    """It was left out of the download's five-minute memory: a corrected choice showed only after that."""
    publish(modrinth)
    cfg = make_config([])
    players(cfg, ["advancements"])
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    builder = PackBuilder(m)
    assert [x["name"] for x in builder.build("x")["skipped"]] == ["advancements"]
    players(cfg, ["advancements"], {"advancements": "beta"})
    m.reload_config()
    assert builder.build("x")["skipped"] == [] and [x["name"] for x in builder.build("x")["mods"]] == ["Better Advancements"]


def test_what_a_players_beta_needs_may_be_a_beta_too(make_config, http, modrinth):
    """As on the server (planner.py): a mod picked with its early builds brings the early builds of what it
    needs, however far down; one picked without them doesn't."""
    modrinth.project("MAPM", "minimap", "Mini Map", server_side="unsupported")
    modrinth.version("MAPM", "2.0-beta", ["1.21.1"], deps=["MLIB"], version_type="beta")
    modrinth.project("MLIB", "map-lib", "Map Library", server_side="unsupported")
    modrinth.version("MLIB", "1.0-beta", ["1.21.1"], deps=["MCOR"], version_type="beta")
    modrinth.project("MCOR", "map-core", "Map Core", server_side="unsupported")
    modrinth.version("MCOR", "1.0", ["1.21.1"])
    modrinth.version("MCOR", "1.1-beta", ["1.21.1"], version_type="beta")
    modrinth.project("OTHM", "other", "Other Mod", server_side="unsupported")
    modrinth.version("OTHM", "1.0", ["1.21.1"], deps=["PLIB"])
    modrinth.project("PLIB", "plain-lib", "Plain Library", server_side="unsupported")
    modrinth.version("PLIB", "1.0", ["1.21.1"])
    modrinth.version("PLIB", "1.1-beta", ["1.21.1"], version_type="beta")
    cfg = make_config([])
    players(cfg, ["minimap", "other"], {"minimap": "beta"})
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    pack = PackBuilder(m).build("x")
    assert {x["name"]: x["version"] for x in pack["mods"]} == {
        "Mini Map": "2.0-beta", "Map Library": "1.0-beta", "Map Core": "1.1-beta", "Other Mod": "1.0", "Plain Library": "1.0"}
    assert pack["skipped"] == [] and pack["problems"] == []


def test_what_a_servers_beta_needs_on_players_computers_may_be_a_beta_too(make_config, http, modrinth):
    """A server mod picked with its early builds needs one only players run, which only has beta builds: the
    server leaves that one off, and friends get it (a server mod's library passes the choice on too)."""
    modrinth.project("VOXS", "voice-server", "Voice Server")
    modrinth.version("VOXS", "1.0", ["1.21.1"], deps=["VLIB"])
    modrinth.project("VLIB", "voice-lib", "Voice Library")
    modrinth.version("VLIB", "1.0", ["1.21.1"], deps=["VCLI"])
    modrinth.project("VCLI", "voice-client", "Voice Client", server_side="unsupported")
    modrinth.version("VCLI", "1.0-beta", ["1.21.1"], version_type="beta")
    m = manager(make_config([ModSpec("modrinth", "voice-server", channel="beta")]), http, ["1.21.1"])
    assert update(m).ok and {x.name for x in m.lock.mods} == {"Voice Server", "Voice Library"}
    got = {x["name"]: x.get("needed_by") for x in PackBuilder(m).build("x")["mods"]}
    assert got == {"Voice Server": None, "Voice Library": None, "Voice Client": "Voice Library"}


def test_the_instant_check_knows_the_players_choice(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    players(m.config, ["advancements", "voicechat"], {"advancements": "beta"})
    m.reload_config()
    r = c.post(f"{ALPHA}/client/check", {})[1]
    assert [x["name"] for x in r["mods"]] == ["Better Advancements"] and [x["mod"] for x in r["problems"]] == ["Simple Voice Chat"], r


# ------------------------------------------------- back to the server, and what must go on working
def test_a_players_beta_put_on_the_server_stays_a_beta(hub_env, modrinth):
    """Manage Mods' tag, from Players to Both: refused before ("only has beta builds"), with no way to agree."""
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    players(m.config, ["voicechat"], {"voicechat": "beta"})
    m.reload_config()
    status, r, _ = c.post(f"{ALPHA}/mods/add", {"source": "modrinth", "id": "voicechat"})
    assert status == 200, r
    assert {s.id: s.channel for s in m.config.mods}["voicechat"] == "beta"
    # One that players don't have is still asked about.
    assert c.post(f"{ALPHA}/mods/add", {"source": "modrinth", "id": "recipes"})[1]["confirm"] == "early:beta"


def test_a_players_only_beta_added_to_a_server_that_exists(hub_env, modrinth):
    """(It worked in 0.31.4 too.) Taking it off the list takes its choice along."""
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    r = c.post(f"{ALPHA}/mods/add-many", {"mods": [{"source": "modrinth", "id": "advancements", "channel": "beta"}]})[1]
    assert r["players"] == ["Better Advancements"] and client(m).channels == {"advancements": "beta"}
    got, left_out = friends_get(m)
    assert got["Better Advancements"] == "client" and left_out == []
    c.post(f"{ALPHA}/client", {"mods": []})
    assert client(m).mods == [] and client(m).channels == {}


def test_a_choice_written_by_hand_as_its_own_table_keeps_the_file_readable(make_config):
    """[client.channels] works too: a change from the page turns it into the line in [client], and never
    leaves a file that can't be read (the same thing twice)."""
    cfg = make_config([])
    players(cfg, ["advancements"])
    text = configmod.read_text(cfg.path)
    configmod.write_text(cfg.path, text + '\n[client.channels]\nadvancements = "beta"  # wanted\n\n[reach]\nway = "home"\n')
    cfg = configmod.load(cfg.root)
    assert cfg.client.channels == {"advancements": "beta"}
    configmod.set_client_mods(cfg.path, ["advancements", "voicechat"], {"advancements": "beta"})  # (no change to the choice)
    assert "[client.channels]" in configmod.read_text(cfg.path)
    configmod.set_client_mods(cfg.path, ["advancements", "voicechat"], {"advancements": "beta", "voicechat": "alpha"})
    cfg = configmod.load(cfg.root)
    assert cfg.client.mods == ["advancements", "voicechat"] and cfg.client.channels == {"advancements": "beta", "voicechat": "alpha"}
    assert "[client.channels]" not in configmod.read_text(cfg.path) and 'way = "home"' in configmod.read_text(cfg.path)


@pytest.mark.parametrize("header", ["[client.channels]", "[ client.channels ]", "[client . channels]", '[client."channels"]',
                                    "  [ 'client' . channels ]  # mine"])
def test_a_table_written_by_hand_in_any_spelling(header, make_config):
    cfg = make_config([])
    players(cfg, ["advancements"])
    text = configmod.read_text(cfg.path)
    configmod.write_text(cfg.path, text + f'\n{header}\nadvancements = "beta"\n# about the next part\n\n[reach]\nway = "home"\n')
    assert configmod.load(cfg.root).client.channels == {"advancements": "beta"}
    configmod.set_client_mods(cfg.path, ["advancements", "voicechat"], {"advancements": "beta", "voicechat": "alpha"})
    assert configmod.load(cfg.root).client.channels == {"advancements": "beta", "voicechat": "alpha"}
    text = configmod.read_text(cfg.path)
    assert header not in text and '\n# about the next part\n\n[reach]\nway = "home"\n' in text


def test_a_players_mod_added_beside_a_table_written_by_hand(hub_env, modrinth):
    """Adding a beta mod only players run wrote the choices a second time: the file couldn't be read after it."""
    hub, c = hub_env
    login(c)
    publish(modrinth)
    m = hub.get("alpha").m
    players(m.config, ["voicechat"])
    configmod.write_text(m.config.path, configmod.read_text(m.config.path) + '\n[client.channels]\nvoicechat = "beta"\n')
    m.reload_config()
    status, r, _ = c.post(f"{ALPHA}/mods/add", {"source": "modrinth", "id": "advancements", "channel": "beta"})
    assert status == 200 and r["side"] == "players", r
    assert client(m).mods == ["voicechat", "advancements"] and client(m).channels == {"voicechat": "beta", "advancements": "beta"}


def test_settings_without_the_choice_still_load(make_config):
    cfg = make_config([])
    players(cfg, ["advancements", "curseforge:123"])
    cfg = configmod.load(cfg.root)
    assert cfg.client.mods == ["advancements", "curseforge:123"] and cfg.client.channels == {}
