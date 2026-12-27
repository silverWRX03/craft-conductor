"""Saved mod lists: save, switch (the current list saved first), download and load back."""

import json

import pytest

from craft_conductor import config as configmod, modsets, packupdate, sides
from craft_conductor.config import ModSpec

from test_hub import login
from test_manager import manager, update


def test_save_switch_and_back(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    before = [(m.source, m.id) for m in d.m.config.mods]
    assert c.post("/api/servers/alpha/modsets/save", {"name": "Plain"})[0] == 200
    configmod.append_mod(d.m.config.path, ModSpec("modrinth", "lithium"))
    d.m.reload_config()
    assert c.post("/api/servers/alpha/modsets/save", {"name": "Fast"})[0] == 200
    names = [x["name"] for x in c.get("/api/servers/alpha/modsets")[1]["sets"]]
    assert names == ["Fast", "Plain"]

    r = c.post("/api/servers/alpha/modsets/restore", {"name": "Plain"})
    assert r[0] == 200 and "Plain" in r[1]["message"]
    assert [(m.source, m.id) for m in d.m.config.mods] == before  # the file says so, comments and all
    sets = {x["name"]: x for x in c.get("/api/servers/alpha/modsets")[1]["sets"]}
    assert "lithium" in sets["Before Plain"]["mods"]  # what it had, kept to go back to

    status, body, headers = c.call("GET", "/api/servers/alpha/modsets/export?name=Fast")
    assert status == 200 and "attachment" in headers["Content-Disposition"]
    exported = body if isinstance(body, dict) else json.loads(body)
    exported["name"] = "Fast (copy)"
    assert c.post("/api/servers/alpha/modsets/import", {"set": exported})[0] == 200
    bad = {**exported, "mods": [{"source": "modrinth", "id": "bad id; rm -rf"}]}
    assert c.post("/api/servers/alpha/modsets/import", {"set": bad})[0] == 400
    assert c.post("/api/servers/alpha/modsets/restore", {"name": "nope"})[0] == 400
    assert c.post("/api/servers/alpha/modsets/delete", {"name": "Fast (copy)"})[0] == 200


def test_a_saved_list_keeps_each_mods_settings(tmp_path, make_config):
    """A mod used as its datapack, or allowed early builds, comes back the same when its list is
    restored (switching lists, or going back with "Before …"); a CurseForge mod can't be a datapack."""
    from craft_conductor import modsets
    cfg = make_config([ModSpec("modrinth", "terralith", datapack=True), ModSpec("modrinth", "betamod", channel="beta"),
                       ModSpec("modrinth", "lithium", required=False)])
    modsets.save(cfg, "Worldgen")
    configmod.set_mods(cfg.path, [ModSpec("modrinth", "lithium")])
    cfg = configmod.load(cfg.root)
    modsets.restore(cfg, "Worldgen")
    mods = [(m.id, m.required, m.channel, m.datapack) for m in configmod.load(cfg.root).mods]
    assert mods == [("terralith", True, None, True), ("betamod", True, "beta", False), ("lithium", False, None, False)]
    entry = modsets.check({"name": "x", "mods": [{"source": "curseforge", "id": "123", "datapack": True}]})
    assert entry["mods"][0]["datapack"] is False


def test_lists_saved_at_the_same_time_are_all_kept(tmp_path, make_config):
    """Two saves at once both wrote mod-sets.tmp: on Windows one failed ("being used by another
    process"), and one could undo the other. They take turns now; so do two server.properties changes."""
    import threading
    from craft_conductor import modsets
    from craft_conductor.properties import read_properties, write_properties
    cfg = make_config([ModSpec("modrinth", "lithium")])
    props = tmp_path / "server.properties"
    errors = []

    def work(i):
        try:
            for j in range(5):
                modsets.save(cfg, f"List {i}-{j}")
                write_properties(props, {f"key-{i}-{j}": "on"})
                read_properties(props)
        except Exception as e:  # (any: the point is that none happens)
            errors.append(e)
    threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert errors == []
    assert {x["name"] for x in modsets.load(cfg)} == {f"List {i}-{j}" for i in range(6) for j in range(5)}
    assert set(read_properties(props)) == {f"key-{i}-{j}" for i in range(6) for j in range(5)}


def test_a_shared_list_whose_mods_arent_a_list_is_refused_plainly():
    """A mod list from a file someone shared, "mods": 5: a TypeError ("internal error")."""
    import pytest
    from craft_conductor import modsets
    for entry in ({"name": "Mine", "mods": 5}, {"name": "Mine", "mods": [], "client_mods": True}):
        with pytest.raises(modsets.ModSetError):
            modsets.check(entry)


def as_saved_before(cfg):
    """The saved lists as 0.31.4 wrote them: nothing about the modpack or the mods' sides."""
    path = cfg.state_dir / modsets.FILE
    lists = json.loads(path.read_text())
    for x in lists:
        for key in ("client_only", "client_skip"):
            x.pop(key, None)
        for m in x["mods"]:
            m.pop("pack", None)
    path.write_text(json.dumps(lists))


@pytest.mark.parametrize("old", [False, True], ids=["saved now", "saved by 0.31.4"])
@pytest.mark.parametrize("updated", [False, True], ids=["at once", "after an update"])
def test_a_mod_moved_to_players_is_on_the_server_again_with_its_list(old, updated, make_config, http, modrinth):
    """Set a mod to Players, then switch to the list from before: the mod wasn't installed, as it was still
    marked as moved off the server (#593)."""
    for pid, slug, name in (("AAA", "goodmod", "Good Mod"), ("BBB", "other", "Other Mod")):
        modrinth.project(pid, slug, name)
        modrinth.version(pid, "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod"), ModSpec("modrinth", "other")]), http, ["1.21.1"])
    assert update(m).ok

    def installed():
        update(m)
        return sorted(x.name for x in m.lock.mods)

    def switch(name):
        modsets.restore(m.config, name)
        m.reload_config()
    modsets.save(m.config, "Both")
    sides.set_side(m, "modrinth:AAA", "players")
    if updated:
        assert installed() == ["Other Mod"]
    modsets.save(m.config, "Players")
    if old:
        as_saved_before(m.config)
    switch("Both")
    assert installed() == ["Good Mod", "Other Mod"] and m.config.client.mods == []
    # A list saved while it was for players: for players again (an old list has it among friends' mods).
    if not old:
        switch("Players")
        assert installed() == ["Other Mod"] and m.config.client.mods == ["AAA"]
        switch("Before Players")
        assert installed() == ["Good Mod", "Other Mod"]


def test_an_old_list_with_a_players_mod_leaves_it_with_players(make_config, http, modrinth):
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    assert update(m).ok
    sides.set_side(m, "modrinth:AAA", "players")
    modsets.save(m.config, "Players")
    as_saved_before(m.config)
    modsets.restore(m.config, "Players")
    assert configmod.load(m.config.root).client.only == ["modrinth:AAA"]


def test_a_saved_list_keeps_the_mods_set_to_server(make_config):
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    configmod.set_value(cfg.path, "client", "skip", '["modrinth:AAA"]')
    cfg = configmod.load(cfg.root)
    modsets.save(cfg, "Server")
    configmod.set_value(cfg.path, "client", "skip", "[]")
    cfg = configmod.load(cfg.root)
    modsets.restore(cfg, "Server")
    cfg = configmod.load(cfg.root)
    assert cfg.client.skip == ["modrinth:AAA"]
    modsets.restore(cfg, "Before Server")
    assert configmod.load(cfg.root).client.skip == []


@pytest.mark.parametrize("old", [False, True], ids=["saved now", "saved by 0.31.4"])
def test_switching_away_and_back_keeps_the_mods_of_the_modpack(old, make_config):
    """After switching to another list and back, the pack's mods counted as added by hand: mods the pack's author
    or you left out were installed, and the pack's next version didn't take off what it dropped (#593)."""
    def marks():
        return {s.id: s.pack for s in configmod.load(cfg.root).mods}
    cfg = make_config([ModSpec("modrinth", "PACKMODA", pack=True), ModSpec("modrinth", "PACKMODB", pack=True),
                       ModSpec("modrinth", "mine")])
    packupdate.record(cfg.root, "modrinth", "PACKPROJ", "PACKV001", "Pack 1", {"modrinth:PACKMODA": "a", "modrinth:PACKMODB": "b"}, [], {}, {})
    cfg = configmod.load(cfg.root)
    modsets.save(cfg, "The pack")
    if old:
        as_saved_before(cfg)
    modsets.add(cfg, {"name": "Other", "mods": [{"id": "lithium"}]})
    modsets.restore(cfg, "Other")
    assert marks() == {"lithium": False}
    modsets.restore(configmod.load(cfg.root), "The pack")
    assert marks() == {"PACKMODA": True, "PACKMODB": True, "mine": False}
    # The pack's next version hasn't got the second one: a list from before it brings that one back as yours.
    packupdate.record(cfg.root, "modrinth", "PACKPROJ", "PACKV002", "Pack 2", {"modrinth:PACKMODA": "a"}, [], {}, {})
    configmod.remove_mod(cfg.path, "modrinth", "PACKMODB")
    modsets.restore(configmod.load(cfg.root), "The pack")
    assert marks() == {"PACKMODA": True, "PACKMODB": False, "mine": False}


def test_a_list_from_another_server_brings_no_modpack(make_config):
    cfg = make_config([ModSpec("modrinth", "mine")])
    modsets.add(cfg, {"name": "Theirs", "mods": [{"id": "PACKMODA", "pack": True}], "client_only": ["modrinth:AAA", "../x", 5]})
    modsets.restore(cfg, "Theirs")
    cfg = configmod.load(cfg.root)
    assert [(s.id, s.pack) for s in cfg.mods] == [("PACKMODA", False)] and cfg.client.only == ["modrinth:AAA"]
    for bad in ({"client_only": "modrinth:AAA"}, {"client_skip": {"a": 1}}):
        with pytest.raises(modsets.ModSetError):
            modsets.check({"name": "Bad", "mods": [], **bad})


def test_a_full_disk_while_a_switch_is_undone_leaves_the_settings_file_whole(make_config, monkeypatch):
    """The disk fills as the lists are switched: the settings file was written over in place then, and left empty (#757)."""
    from test_setup import fill_the_disk
    cfg = make_config([ModSpec("modrinth", "lithium")])
    modsets.save(cfg, "One")
    configmod.set_mods(cfg.path, [ModSpec("modrinth", "sodium")])
    cfg = configmod.load(cfg.root)
    with monkeypatch.context() as m:
        def full(*a, **k):
            fill_the_disk(m)
            cfg.path.with_name("more").write_text("x")
        m.setattr(configmod, "set_client_mods", full)
        with pytest.raises(OSError, match="No space left"):
            modsets.restore(cfg, "One")
    assert [x.id for x in configmod.load(cfg.root).mods] in (["lithium"], ["sodium"])
    # Anything else that goes wrong: as it was.
    before = cfg.path.read_bytes()
    monkeypatch.setattr(configmod, "set_client_mods", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        modsets.restore(cfg, "One")
    assert cfg.path.read_bytes() == before
