"""Friends get what the server runs, also after an update that brought new mods was undone (#594): those mods are
noted in craft-conductor.lock.json, and friends' mods leave them out until an update installs them. A mod that's
only waiting for its first update is on Both, as before (#380, test_one_mod_list.py)."""

import json
import os
import threading

import pytest

from craft_conductor import backup, config as configmod, lock as lockmod, manager as managermod, sides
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


def saved_as_here(m) -> dict:
    """The mods of undone updates, the same in the lock file as here."""
    assert lockmod.load(m.config.root).undone == m.lock.undone
    return m.lock.undone


def open_elsewhere(m, seconds=0.2):
    """craft-conductor.lock.json open in another program for a moment (an antivirus, OneDrive)."""
    f = open(m.config.root / lockmod.LOCK_NAME, encoding="utf-8")
    threading.Timer(seconds, f.close).start()


only_windows = pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to replace a file that's open")


@only_windows
def test_removing_a_mod_waits_for_the_lock_file(alpha):
    m, c = alpha
    add(c, "newmod", "othermod")
    undone(m)
    open_elsewhere(m)
    assert c.post(f"{BASE}/mods/remove", {"source": "modrinth", "id": "newmod"})[0] == 200
    assert set(saved_as_here(m)) == {"modrinth:othermod"}


@only_windows
def test_an_update_that_worked_waits_for_the_lock_file(alpha, monkeypatch):
    """(It was undone.)"""
    m, c = alpha
    add(c, "othermod")
    save = lockmod.save

    def held(*a, **k):
        monkeypatch.setattr(lockmod, "save", save)
        open_elsewhere(m)
        save(*a, **k)
    start = m.start_server

    def started(lock):
        proc = start(lock)
        monkeypatch.setattr(lockmod, "save", held)
        return proc
    monkeypatch.setattr(m, "start_server", started)
    assert update(m).ok and (m.mods_dir / "OTH-1.0.jar").exists()
    assert "modrinth:OTH" in {x.key for x in lockmod.load(m.config.root).mods}


def test_a_removed_mod_is_forgotten_the_next_time_when_that_cant_be_saved(alpha, monkeypatch):
    """(It was forgotten only here: after a restart, friends didn't get it when it was added again.)"""
    m, c = alpha
    add(c, "newmod", "othermod")
    undone(m)

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as mp:
        mp.setattr(lockmod, "save", full)
        assert c.post(f"{BASE}/mods/remove", {"source": "modrinth", "id": "newmod"})[0] == 200
        assert set(saved_as_here(m)) == {"modrinth:newmod", "modrinth:othermod"}
    m.reload_config()
    assert set(saved_as_here(m)) == {"modrinth:othermod"}


@pytest.mark.parametrize("when", ["an update check", "the server starts with an update", "an update was just saved", "an update was just undone"])
def test_a_mod_removed_at_that_very_moment_is_forgotten(when, alpha, modrinth, monkeypatch):
    m, c = alpha
    add(c, "newmod", "othermod")
    undone(m)
    sides.set_side(m, "modrinth:OTH", "players")  # (still on the list, but no update of the server's has it)
    assert set(m.lock.undone) == {"modrinth:newmod", "modrinth:othermod"}
    removing = threading.Thread(target=lambda: c.post(f"{BASE}/mods/remove", {"source": "modrinth", "id": "othermod"}))

    def then(real, where, before=False):
        def wrapper(*a, **k):
            got = None if before else real(*a, **k)
            if not removing.ident:
                removing.start()
                removing.join(1)  # (or it waits until this is done)
            return real(*a, **k) if before else got
        monkeypatch.setattr(where, real.__name__, wrapper)
    if when == "an update check":
        then(managermod.left_out, managermod)
    elif when == "the server starts with an update":
        then(m.start_server, m)
    else:
        then(m._journal_end, m, before=True)
    if when != "an update was just undone":
        modrinth.version("NEW", "1.1", ["1.21.1"], deps=["LIB"])
    if when == "an update check":
        m.lock.failed_plans.clear()
        m._note_left_out(m.planner().decide(None).plan)
    else:
        assert update(m).ok == (when != "an update was just undone")
    removing.join(10)
    assert set(saved_as_here(m)) == ({"modrinth:newmod"} if when in ("an update check", "an update was just undone") else set())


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


# ------------------------------------------------------------------ mods friends had before the server got them too (#627)
@pytest.fixture
def theirs(alpha, modrinth):
    """alpha, with two mods for players only, which friends have. The server doesn't start with Bad Map."""
    m, c = alpha
    modrinth.project("MAPM", "minimap", "Mini Map")
    modrinth.version("MAPM", "1.0", ["1.21.1"])
    modrinth.project("BADM", "badmap", "Bad Map")
    modrinth.version("BADM", "1.0", ["1.21.1"], filename="crash-BAD-1.0.jar")
    configmod.set_client_mods(m.config.path, [*m.config.client.mods, "minimap", "badmap"], {})
    m.reload_config()
    assert set(friends(m)) == {"Good Mod", "Mini Map", "Bad Map"}
    return m, c


def to_server(c, slug, side):
    """What the Mods page sends for a Players mod set to Both or Server (app-mods.js, toServer)."""
    source, mod_id = slug.split(":") if ":" in slug else ("modrinth", slug)
    r = c.post(f"{BASE}/mods/add", {"source": source, "id": mod_id})
    assert r[0] == 200, r[1]
    if side == "server":
        mods = c.get(f"{BASE}/client")[1]["mods"]
        assert c.post(f"{BASE}/client", {"mods": [x for x in mods if x != slug]})[0] == 200
    assert c.post(f"{BASE}/mods/side", {"key": r[1]["key"], "side": side})[0] == 200


def sides_of(m):
    return {x["name"]: x["side"] for x in PackBuilder(m).build("mc.example.com")["mods"] if x["name"] != "Fabric API"}


def test_a_players_mod_set_to_both_stays_with_friends_all_the_time(theirs, http):
    m, c = theirs
    to_server(c, "minimap", "both")
    for now in (m, again(m, http)):  # (before the update)
        assert sides_of(now) == {"Good Mod": "both", "Mini Map": "both", "Bad Map": "client"}
    assert update(m).ok and "Mini Map" in {x.name for x in m.lock.mods}
    assert sides_of(m) == {"Good Mod": "both", "Mini Map": "both", "Bad Map": "client"} and left_out(m) == []


@pytest.mark.parametrize("how", ["Both on the Mods page", "the mod browser", "with a new mod"])
def test_friends_keep_a_mod_they_had_when_the_update_is_undone(how, theirs, http):
    m, c = theirs
    if how == "Both on the Mods page":
        to_server(c, "badmap", "both")
    else:
        add(c, *(["badmap"] if how == "the mod browser" else ["minimap", "newmod"]))
    undone(m)
    for now in (m, again(m, http)):
        assert set(friends(now)) == {"Good Mod", "Mini Map", "Bad Map"}
        assert left_out(now) == (["New Mod", "Some Library"] if how == "with a new mod" else [])


def test_a_players_mod_set_to_server_leaves_friends_download(theirs):
    m, c = theirs
    to_server(c, "minimap", "server")
    assert set(friends(m)) == {"Good Mod", "Bad Map"} and m.config.client.kept == []
    assert update(m).ok and set(friends(m)) == {"Good Mod", "Bad Map"}


def test_a_mod_that_went_to_players_and_is_tried_on_both_again(alpha):
    """New Mod stopped the server, went to Players, and is set to Both once more: friends keep it now."""
    m, c = alpha
    add(c, "newmod")
    undone(m)
    sides.set_side(m, "modrinth:NEW", "players")
    assert set(friends(m)) == {"Good Mod", "New Mod", "Some Library"}
    assert c.post(f"{BASE}/mods/side", {"key": "modrinth:NEW", "side": "both"})[0] == 200
    assert "New Mod" in friends(m) and left_out(m) == []  # (before the update)
    m.lock.failed_plans.clear()  # (the same mods again: tried at once)
    undone(m)
    assert "New Mod" in friends(m) and left_out(m) == []


def test_taken_off_the_players_list_it_is_new_again(theirs):
    m, c = theirs
    to_server(c, "badmap", "both")
    assert m.config.client.kept == ["badmap"]
    undone(m)
    assert c.post(f"{BASE}/mods/remove", {"source": "modrinth", "id": "badmap"})[0] == 200
    assert "Bad Map" in friends(m)  # (only friends' now, as before)
    assert c.post(f"{BASE}/client", {"mods": [x for x in m.config.client.mods if x != "badmap"]})[0] == 200
    assert "Bad Map" not in friends(m) and m.config.client.kept == []
    m.lock.failed_plans.clear()
    add(c, "badmap")
    undone(m)
    assert set(friends(m)) == {"Good Mod", "Mini Map"} and left_out(m) == ["Bad Map"]


def test_a_saved_list_that_puts_a_players_mod_on_the_server_too(theirs):
    m, c = theirs
    mods = [{"source": "modrinth", "id": x, "required": True, "channel": None, "datapack": False} for x in ("goodmod", "badmap", "newmod")]
    entry = {"name": "All", "saved": 1, "minecraft": "1.21.1", "client_mods": [*m.config.client.mods, "newmod"],
             "client_channels": {}, "mods": mods}
    assert c.post(f"{BASE}/modsets/import", {"set": entry})[0] == 200
    assert c.post(f"{BASE}/modsets/restore", {"name": "All"})[0] == 200
    assert m.config.client.kept == ["badmap"]
    undone(m)
    assert {"Mini Map", "Bad Map"} <= set(friends(m)) and left_out(m)[0] == "New Mod"


def test_a_saved_list_that_brings_a_mod_back_from_players(alpha):
    """It was on the server when the list was saved, and set to Players since."""
    m, c = alpha
    assert c.post(f"{BASE}/modsets/save", {"name": "With"})[0] == 200
    assert c.post(f"{BASE}/mods/side", {"key": "modrinth:AAA", "side": "players"})[0] == 200
    assert update(m).ok and "Good Mod" in friends(m) and "Good Mod" not in {x.name for x in m.lock.mods}
    assert c.post(f"{BASE}/modsets/restore", {"name": "With"})[0] == 200
    assert m.config.client.only == [] and m.config.client.kept == ["goodmod"]
    add(c, "newmod")
    undone(m)
    assert "Good Mod" in friends(m) and left_out(m)[0] == "New Mod"


def test_a_curseforge_mod_set_to_both_stays_too(theirs, http):
    from test_sides import serve_curseforge
    m, c = theirs
    serve_curseforge(http, {"cfmap": (4242, "Cf Map")})
    configmod.set_value(m.config.path, "curseforge", "api_key", '"k"')
    configmod.set_client_mods(m.config.path, [*m.config.client.mods, "curseforge:4242"], {})
    m = again(m, http)
    assert sides_of(m)["Cf Map"] == "client"
    m, c = theirs
    m.reload_config()
    to_server(c, "curseforge:4242", "both")
    assert m.config.client.kept == ["curseforge:4242"] and sides_of(again(m, http))["Cf Map"] == "both"
    # Removed from the server, the page asks about friends' download too, as for one from Modrinth.
    row = next(x for x in c.get(f"{BASE}/mods")[1]["configured"] if x["source"] == "curseforge")
    assert row["for_players"] == "curseforge:4242"


@pytest.mark.parametrize("odd", ['5', '"x"', '[5, "nobody", ["x"]]', '{a = 1}'])
def test_an_odd_note_in_the_settings_file_is_ignored(odd, theirs):
    m, c = theirs
    configmod.set_value(m.config.path, "client", "kept", odd)
    m.reload_config()
    assert m.config.client.kept == []
    to_server(c, "minimap", "both")
    assert m.config.client.kept == ["minimap"] and "Mini Map" in friends(m)
