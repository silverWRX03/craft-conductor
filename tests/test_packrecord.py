"""The record of what a modpack put on a server is made again when it's missing (packrecord.py, #589)."""

import json
import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import config as configmod, modpack, packrecord, packupdate, transfer
from craft_conductor.config import ModSpec, Pin
from craft_conductor.mods.modrinth import API as MODRINTH

from test_manager import manager, update
from test_pack_friends import HUB, by_hand, elsewhere, files, leaves_modrinth, move_to, on_server, players_only, server
from test_pack_update import build, publish
from test_transfer import pack_server


@pytest.fixture
def pack(make_config, http, modrinth):
    """A server made from a modpack, one of whose mods the owner had added already and one of which was left
    out; its record is gone, as after importing an export made before the fix."""
    good, old = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "OLDMODAA", "OLDV0001", "Old Mod")
    cut, mine = build(http, modrinth, "CUTMODAA", "CUTV0001", "Cut Mod"), build(http, modrinth, "MINEMODA", "MINEV001", "Mine Mod")
    modrinth.version("MINEMODA", "5.0", ["1.21.1"])
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good, old, cut, mine],
            {"overrides/config/a.txt": "one", "overrides/config/mine.txt": "pack", "overrides/mods/own.jar": "the pack's own"})
    cfg = make_config([ModSpec("modrinth", "MINEMODA")])
    modpack.apply(cfg.root, "PACKV001", http, exclude=[cut["path"]])
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.server_dir / "config" / "mine.txt").write_text("mine")
    before = packupdate.load_state(cfg.root)
    packupdate.state_path(cfg.root).unlink()
    good2, new = build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod"), build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [good2, new, cut],
            {"overrides/config/a.txt": "two", "overrides/config/mine.txt": "pack 2"})
    return SimpleNamespace(m=m, before=before, root=cfg.root, d=SimpleNamespace(m=m, proc=None, want_running=False, last_check=None))


def test_the_record_is_as_it_was(pack, http):
    packrecord.ensure(pack.m)
    assert packupdate.load_state(pack.root) == pack.before
    http.downloads.clear()
    packrecord.ensure(pack.m)
    assert not http.downloads  # (once is enough)


def test_a_pack_update_after_it_is_as_on_a_server_that_never_moved(pack):
    packrecord.ensure(pack.m)
    message = packupdate.run(pack.d, "PACKV002")
    m = pack.m
    mods = {x.name: x.version_id for x in m.lock.mods}
    assert mods.pop("Mine Mod")                                          # yours, though the pack had it and dropped it
    assert mods == {"Good Mod": "GOODV002", "New Mod": "NEWV0001"}       # (Old Mod went, Cut Mod stays out)
    assert (m.server_dir / "config" / "mine.txt").read_text() == "mine"  # your change is kept, and named
    assert "kept your changes to config/mine.txt" in message and "left out as before: Cut Mod" in message
    assert (m.server_dir / "config" / "a.txt").read_text() == "two" and not (m.mods_dir / "own.jar").exists()


def test_a_damaged_record_is_made_again(pack):
    packupdate.state_path(pack.root).write_text("{")
    packrecord.ensure(pack.m)
    assert packupdate.load_state(pack.root) == pack.before


@pytest.mark.parametrize("gone", ["the version", "its file", "another file"])
def test_nothing_changes_when_the_packs_version_cant_be_had(pack, http, gone):
    version = http.json[f"{MODRINTH}/version/PACKV001"]
    if gone == "the version":
        del http.json[f"{MODRINTH}/version/PACKV001"]
    elif gone == "its file":
        del http.files[version["files"][0]["url"]]
    else:  # (not the file Modrinth has the checksum of)
        http.files[version["files"][0]["url"]] = http.files[http.json[f"{MODRINTH}/version/PACKV002"]["files"][0]["url"]]
    settings = pack.m.config.path.read_bytes()
    with pytest.raises(modpack.ModpackError, match=r"^nothing was changed: .* it couldn't get Test Pack 1\.0 again: \w"):
        packrecord.ensure(pack.m)
    assert not packupdate.state_path(pack.root).exists() and pack.m.config.path.read_bytes() == settings


def test_a_server_without_a_pack_is_left_alone(make_config, http):
    m = manager(make_config(), http, ["1.21.1"])
    packrecord.ensure(m)
    assert not packupdate.state_path(m.config.root).exists()


def test_whose_mods_they_are(make_config):
    """The owner's own stay the owner's, players' mods too; one held at the pack's file goes with the pack."""
    cfg = make_config()
    for pid, theirs in (("1", True), ("2", True), ("3", False), ("4", False)):
        configmod.append_mod(cfg.path, ModSpec("curseforge", pid, pack=theirs))
    for key, version in (("1", "11"), ("2", "99"), ("4", "41"), ("20", "201"), ("21", "999")):
        configmod.set_pin(cfg.path, f"curseforge:{key}", Pin(version, "1.21.1"))
    configmod.set_value(cfg.path, "client", "mods", json.dumps(["curseforge:20", "curseforge:21", "curseforge:23"]))
    has = {side: {f"curseforge:{pid}": packupdate.Mod(f"curseforge:{pid}", version, pid) for pid, version in listed}
           for side, listed in (("server", (("1", "11"), ("2", "21"), ("3", "31"), ("4", "41"), ("5", "51"))),
                                ("friends", (("20", "201"), ("21", "211"), ("22", "221"), ("23", "231"))))}
    mods, removed, friends, theirs = packrecord._as_now(
        configmod.load(cfg.root), packupdate.Pack("curseforge", "500", "9001", "Big Pack", "1.21.1", "fabric", **has))
    assert mods == {"curseforge:1": "11", "curseforge:2": "21", "curseforge:4": "41"}  # (2: the pack's, held at another file)
    assert removed == ["curseforge:5"]
    assert friends == {"curseforge:20": "201", "curseforge:22": "221"} and theirs  # (22 was taken out of the download: it stays out)


def no_record(m) -> dict:
    """The server's record, taken away from it."""
    before = packupdate.load_state(m.config.root)
    packupdate.state_path(m.config.root).unlink()
    return before


def test_what_a_modrinth_pack_gives_players_is_in_it_too(make_config, http, modrinth):
    """Its players' mods, the ones that aren't on Modrinth, and mods gone from Modrinth before or since (#590)."""
    good, gone, since, cut = (build(http, modrinth, pid, vid, name) for pid, vid, name in (
        ("GOODMODA", "GOODV001", "Good Mod"), ("GONEMODA", "GONEV001", "Gone Mod"), ("SINCEMOD", "SINCEV01", "Since Mod"),
        ("CUTMODAA", "CUTV0001", "Cut Mod")))
    mini, menu = players_only(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map"), players_only(http, modrinth, "MENUMODA", "MENUV001", "Menu Mod")
    leaves_modrinth(http, "GONEMODA", "GONEV001")
    m = server(http, make_config, [good, gone, since, cut, mini, menu, elsewhere(http, HUB.format("1.0")),
                                   elsewhere(http, HUB.format("2.0").replace("hubmod", "menu"), server="unsupported")])
    configmod.remove_mod(m.config.path, "modrinth", "CUTMODAA")
    configmod.set_value(m.config.path, "client", "mods", '["MINIMAPA"]')  # (Menu Mod was taken out of friends' mods)
    m.reload_config()
    assert update(m).ok
    leaves_modrinth(http, "SINCEMOD", "SINCEV01")
    leaves_modrinth(http, "CUTMODAA", "CUTV0001")
    names, links, before = files(m), by_hand(m), no_record(m)
    assert set(before["players"]) == {"mods/GoneMod-GONEV001.jar", "mods/hubmod-1.0.jar", "mods/menu-2.0.jar"} and len(links) == 2
    packrecord.ensure(m)
    # (the one you removed is written down as removed, as the next update of the pack would)
    assert packupdate.load_state(m.config.root) == {
        **before, "removed": ["modrinth:CUTMODAA"], "mods": {k: v for k, v in before["mods"].items() if k != "modrinth:CUTMODAA"}}
    assert (files(m), by_hand(m)) == (names, links)


def from_an_old_export(m, http, tmp_path):
    """The server as another computer has it after importing an export of 0.31.4's, which left the record out."""
    archive = transfer.export(m, tmp_path / "new.craft-conductor.zip")
    old = tmp_path / "old.craft-conductor.zip"
    with zipfile.ZipFile(archive) as z, zipfile.ZipFile(old, "w") as out:
        for i in z.infolist():
            if i.filename != "modpack.json":
                out.writestr(i, z.read(i))
    transfer.import_into(old, tmp_path / "there")
    assert not packupdate.state_path(tmp_path / "there").exists()
    return manager(configmod.load(tmp_path / "there"), http, ["1.21.1"])


def test_a_server_from_an_older_export(tmp_path, make_config, http, modrinth):
    m = from_an_old_export(pack_server(make_config, http, modrinth), http, tmp_path)
    told = packupdate.preview(m, "PACKV002")
    assert told["added"] == ["New Mod"] and told["removed"] == ["Old Mod"] and told["kept_removed"] == ["Cut Mod"], told
    message = packupdate.run(SimpleNamespace(m=m, proc=None, want_running=False, last_check=None), "PACKV002")
    assert {x.name: x.version_id for x in m.lock.mods} == {"Good Mod": "GOODV002", "New Mod": "NEWV0001"}
    assert (m.server_dir / "config" / "mine.txt").read_text() == "mine" and "config/mine.txt" in message


def test_a_server_from_an_older_export_stays_as_it_is_when_the_packs_version_is_gone(tmp_path, make_config, http, modrinth):
    m = from_an_old_export(pack_server(make_config, http, modrinth), http, tmp_path)
    del http.json[f"{MODRINTH}/version/PACKV001"]
    settings, mods = m.config.path.read_bytes(), sorted(p.name for p in m.mods_dir.iterdir())
    for go in (lambda: packupdate.preview(m, "PACKV002"),
               lambda: packupdate.run(SimpleNamespace(m=m, proc=None, want_running=False, last_check=None), "PACKV002")):
        with pytest.raises(modpack.ModpackError, match="^nothing was changed: "):
            go()
    assert m.config.path.read_bytes() == settings and sorted(p.name for p in m.mods_dir.iterdir()) == mods
    assert (m.server_dir / "config" / "mine.txt").read_text() == "mine"


def test_friends_of_a_server_from_an_older_export_get_the_packs_players_mods(tmp_path, make_config, http, modrinth):
    """0.31.4 left a Modrinth pack's players' mods out of the server's settings (#590): its first pack update adds
    them all, also the ones the version it was on had already. Nothing half of them before that."""
    good, mini = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), players_only(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map")
    here = server(http, make_config, [good, mini, elsewhere(http, HUB.format("1.0"))])
    configmod.set_value(here.config.path, "client", "mods", "[]")
    configmod.set_pin(here.config.path, "modrinth:MINIMAPA", None)
    here.reload_config()
    m = from_an_old_export(here, http, tmp_path)
    new = players_only(http, modrinth, "NEWMINIA", "NMINV001", "New Mini")
    lines = [build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod"), mini, new, elsewhere(http, HUB.format("1.1"))]
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", lines, {})
    assert packupdate.preview(m, "PACKV002")["friends_added"] == ["Mini Map", "New Mini"]
    assert files(m) == {"GoodMod-GOODV001.jar"} and by_hand(m) == {}
    move_to(m, http, "PACKV002", lines)
    assert files(m) == {"GoodMod-GOODV002.jar", "MiniMap-MINIV001.jar", "NewMini-NMINV001.jar"}
    assert list(by_hand(m).values()) == [HUB.format("1.1")] and on_server(m) == {"GoodMod-GOODV002.jar", "hubmod-1.1.jar"}
