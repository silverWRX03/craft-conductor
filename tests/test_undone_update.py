"""Friends get what the server runs, also after an update that brought new mods was undone (#594): those mods are
noted in craft-conductor.lock.json, and friends' mods leave them out until an update installs them. A mod that's
only waiting for its first update is on Both, as before (#380, test_one_mod_list.py)."""

import json

import pytest

from craft_conductor import backup, config as configmod, lock as lockmod, sides
from craft_conductor.clientpack import PackBuilder

from test_hub import login
from test_manager import manager, update

BASE = "/api/servers/alpha"


@pytest.fixture
def alpha(hub_env, modrinth):
    """A server with Good Mod on it, and mods on Modrinth that run on both sides. New Mod stops the server."""
    hub, c = hub_env
    login(c)
    modrinth.project("LIB", "somelib", "Some Library")
    modrinth.version("LIB", "1.0", ["1.21.1"])
    modrinth.project("NEW", "newmod", "New Mod")
    modrinth.version("NEW", "1.0", ["1.21.1"], filename="crash-NEW-1.0.jar", deps=["LIB"])
    modrinth.project("OTH", "othermod", "Other Mod")
    modrinth.version("OTH", "1.0", ["1.21.1"])
    m = hub.get("alpha").m
    add(c, "goodmod")
    assert update(m).ok
    return m, c


def add(c, *slugs):
    r = c.post(f"{BASE}/mods/add-many", {"mods": [{"source": "modrinth", "id": x} for x in slugs]})
    assert r[0] == 200 and len(r[1]["added"]) == len(slugs), r[1]


def undone(m):
    r = update(m)
    assert not r.ok and "rolled back" in r.message, r.message


def friends(m):
    """What friends get, but for Fabric API: name -> version."""
    return {x["name"]: x["version"] for x in PackBuilder(m).build("mc.example.com")["mods"] if x["name"] != "Fabric API"}


def left_out(m):
    return [x["name"] for x in PackBuilder(m).build("mc.example.com")["skipped"]]


def again(m, http):
    """Craft Conductor, started again."""
    return manager(configmod.load(m.config.root), http, ["1.21.1"])


def test_friends_dont_get_the_mods_of_an_undone_update(alpha, http):
    m, c = alpha
    add(c, "newmod", "othermod")
    assert set(friends(m)) == {"Good Mod", "New Mod", "Some Library", "Other Mod"}  # (waiting for the update: #380)
    undone(m)
    for now in (m, again(m, http)):
        assert friends(now) == {"Good Mod": "1.0"} and left_out(now) == ["New Mod", "Some Library", "Other Mod"]
    # The Friends page gets which ones they are.
    skipped = c.get(f"{BASE}/client")[1]["pack"]["skipped"]
    assert [(x["name"], x["undone"]) for x in skipped] == [("New Mod", True), ("Some Library", True), ("Other Mod", True)]


def test_a_mod_that_was_only_updated_stays_at_the_servers_version(alpha, modrinth):
    m, c = alpha
    modrinth.version("AAA", "2.0", ["1.21.1"])
    add(c, "newmod")
    undone(m)
    assert friends(m) == {"Good Mod": "1.0"}


def test_they_get_it_once_an_update_installs_it(alpha, http, modrinth):
    m, c = alpha
    add(c, "newmod")
    undone(m)
    modrinth.version("NEW", "1.1", ["1.21.1"], deps=["LIB"])
    assert update(m).ok
    assert m.lock.undone == lockmod.load(m.config.root).undone == {}
    assert friends(m) == {"Good Mod": "1.0", "New Mod": "1.1", "Some Library": "1.0"} and left_out(m) == []


def test_removed_and_added_again_it_waits_for_its_first_update(alpha, http):
    m, c = alpha
    add(c, "newmod", "othermod")
    undone(m)
    assert c.post(f"{BASE}/mods/remove", {"source": "modrinth", "id": "newmod"})[0] == 200
    assert set(m.lock.undone) == set(lockmod.load(m.config.root).undone) == {"modrinth:othermod"}
    add(c, "newmod")
    for now in (m, again(m, http)):
        assert set(friends(now)) == {"Good Mod", "New Mod", "Some Library"} and left_out(now) == ["Other Mod"]


def test_one_set_to_players_since_goes_to_friends(alpha):
    m, c = alpha
    add(c, "newmod")
    undone(m)
    sides.set_side(m, "modrinth:NEW", "players")
    assert set(friends(m)) == {"Good Mod", "New Mod", "Some Library"}


@pytest.mark.parametrize("why", ["the players had it", "a players' mod needs it", "a server mod needs it"])
def test_a_library_other_mods_need_too_stays(why, alpha, modrinth):
    m, c = alpha
    path = m.config.path
    if why == "the players had it":
        configmod.set_client_mods(path, ["somelib", *m.config.client.mods], {})
    elif why == "a players' mod needs it":
        modrinth.project("MAPM", "minimap", "Mini Map", server_side="unsupported")
        modrinth.version("MAPM", "1.0", ["1.21.1"], deps=["LIB"])
        configmod.set_client_mods(path, [*m.config.client.mods, "minimap"], {})
    else:  # (Good Mod's next version, in the same update)
        modrinth.version("AAA", "2.0", ["1.21.1"], deps=["LIB"])
    m.reload_config()
    add(c, "newmod")
    undone(m)
    assert set(friends(m)) - {"Mini Map"} == {"Good Mod", "Some Library"} and left_out(m) == ["New Mod"]


@pytest.mark.parametrize("restored", ["by itself", "by hand"])
def test_an_update_that_was_cut_off_counts_too(restored, alpha, http, monkeypatch):
    m, c = alpha
    add(c, "newmod")

    def cut_off(*a, **k):
        raise KeyboardInterrupt  # (as when the computer goes off: nothing after it runs)
    monkeypatch.setattr(m, "_swap", cut_off)
    with pytest.raises(KeyboardInterrupt):
        update(m)
    now = again(m, http)
    assert now.journal_path.exists() and now.lock.undone == {}
    if restored == "by itself":
        assert "was put back" in now.recover()
    else:
        backup.restore(backup.list_backups(now.config.backups.dir)[-1], now.server_dir)
        now.forget_interrupted_update()
    for x in (now, again(m, http)):
        assert friends(x) == {"Good Mod": "1.0"} and left_out(x) == ["New Mod", "Some Library"]


@pytest.mark.parametrize("odd", [5, "x", ["modrinth:newmod"], {"modrinth:newmod": []}, {"modrinth:newmod": "NEW"},
                                 {"modrinth:newmod": [5]}, {"modrinth:newmod": [None, "x"]}, None])
def test_an_odd_note_in_the_lock_file_is_ignored(odd, alpha, http):
    m, c = alpha
    add(c, "newmod")
    path = m.config.root / lockmod.LOCK_NAME
    path.write_text(json.dumps({**json.loads(path.read_text()), "undone": odd}))
    now = again(m, http)
    assert now.lock.undone == {} and now.lock.minecraft == "1.21.1"
    assert set(friends(now)) == {"Good Mod", "New Mod", "Some Library"}
