"""A modpack's next version is for another Minecraft: its own mod files (#722), and mods whose file didn't change (#723)."""

import pytest

from craft_conductor import config as configmod, modpack, packupdate
from craft_conductor.clientpack import PackBuilder
from craft_conductor.config import Pin
from craft_conductor.mods.modrinth import API as MODRINTH

from test_manager import manager, update
from test_pack_update import build, daemon_of, publish

SAME = "modrinth:SAMEMODA"
MAP = "modrinth:MAPMODAA"


@pytest.fixture
def pack(make_config, http, modrinth):
    """A server on 1.21.1 from version 1.0 of a pack; version 1.1 is for 1.21.2. Both have a mod file of the pack's own, and
    the same file of Same Mod and of Map Mod (players' only), which Modrinth lists for 1.21.1."""
    same, players = build(http, modrinth, "SAMEMODA", "SAMEV001", "Same Mod"), build(http, modrinth, "MAPMODAA", "MAPV0001", "Map Mod")
    players["env"]["server"] = "unsupported"
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z",
            [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), same, players], {"overrides/mods/core-1.0.jar": "core 1"})
    good = build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod")
    http.json[f"{MODRINTH}/version/GOODV002"]["game_versions"] = ["1.21.2"]
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [good, same, players],
            {"overrides/mods/core-1.1.jar": "core 2"}, minecraft="1.21.2")
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1", "1.21.2"])
    assert update(m).ok
    assert jars(m) == ["GoodMod-GOODV001.jar", "SameMod-SAMEV001.jar", "core-1.0.jar"]
    return m


def jars(m):
    return sorted(p.name for p in m.mods_dir.iterdir())


def friends(m):
    return sorted(x["filename"] for x in PackBuilder(m).build("mc.example.com")["mods"])


def test_the_pack_goes_to_its_version_for_another_minecraft(pack):
    m = pack
    what = packupdate.preview(m, "PACKV002")
    assert (what["minecraft"], what["updated"], what["friends_updated"]) == ("1.21.2", 1, 0)
    packupdate.run(daemon_of(m), "PACKV002")
    assert m.lock.minecraft == "1.21.2" and jars(m) == ["GoodMod-GOODV002.jar", "SameMod-SAMEV001.jar", "core-1.1.jar"]
    assert friends(m) == ["GoodMod-GOODV002.jar", "MapMod-MAPV0001.jar", "SameMod-SAMEV001.jar"]
    assert m.config.pins[SAME] == Pin("SAMEV001", "1.21.2") and m.config.pins[MAP] == Pin("MAPV0001", "1.21.2")
    assert m.check()[1].empty


def test_one_that_fails_leaves_the_pins_and_the_packs_file(pack, monkeypatch):
    m = pack
    before, start = m.config.path.read_text(), m.start_server

    def stops(lock=None):
        if lock is not None:
            raise RuntimeError("it stopped")
        return start()
    monkeypatch.setattr(m, "start_server", stops)
    with pytest.raises(modpack.ModpackError, match="rolled back"):
        packupdate.run(daemon_of(m), "PACKV002")
    assert m.config.path.read_text() == before and m.lock.minecraft == "1.21.1"
    assert jars(m) == ["GoodMod-GOODV001.jar", "SameMod-SAMEV001.jar", "core-1.0.jar"]


@pytest.mark.parametrize("yours", ["mine.jar", "core-1.0.jar"])
def test_a_file_of_yours_still_stops_it(pack, yours):
    """One you added, or one of the pack's that you changed."""
    m = pack
    (m.mods_dir / yours).write_text("mine")
    with pytest.raises(modpack.ModpackError, match=f"Can't use {yours}: this local file has no verified build"):
        packupdate.run(daemon_of(m), "PACKV002")
    assert m.lock.minecraft == "1.21.1" and (m.mods_dir / yours).read_text() == "mine"


def test_the_packs_file_still_stops_any_other_update_of_minecraft(pack):
    m = pack
    assert {b.name for b in m.check("1.21.2")[0].blocked[0].blockers} >= {"core-1.0.jar"}


def test_a_mod_you_hold_at_another_build_stays_held_there(pack, http, modrinth):
    m = pack
    build(http, modrinth, "SAMEMODA", "SAMEV000", "Same Mod")
    configmod.set_pin(m.config.path, SAME, Pin("SAMEV000", "1.21.1"))
    m.reload_config()
    with pytest.raises(modpack.ModpackError, match="Same Mod is held at"):
        packupdate.run(daemon_of(m), "PACKV002")
    assert m.config.pins[SAME] == Pin("SAMEV000", "1.21.1")
