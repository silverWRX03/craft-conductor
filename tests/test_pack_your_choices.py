"""What you did with a modpack's mods stays so with its next version: its own mod files that you switched off or removed
(#736), and the mods that you moved to Players (#737)."""

import pytest

from craft_conductor import config as configmod, modpack, packupdate, sides
from craft_conductor.clientpack import PackBuilder, client_dir
from craft_conductor.mods import curseforge as cf

from test_manager import manager, update
from test_pack_update import build, daemon_of, publish

SHINY = "modrinth:SHINYMOD"


@pytest.fixture
def pack(make_config, http, modrinth):
    """A server from version 1.0 of a pack, with a mod file of the pack's own and a mod for players; and ``next``, which
    makes its next version: with these mod files of its own, and without Shiny Mod and Mini Map."""
    good, shiny = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "SHINYMOD", "SHINYV01", "Shiny Mod")
    players = build(http, modrinth, "MINIMAPA", "MINIV001", "Mini Map")
    players["env"]["server"] = "unsupported"
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good, shiny, players],
            {"overrides/mods/core-1.0.jar": "core 1", "overrides/config/a.txt": "one"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok

    def next_one(own: dict[str, str], nr: int = 2):
        publish(http, f"PACKV00{nr}", f"Test Pack 1.{nr - 1}", f"2026-0{nr}-01T00:00:00Z",
                [build(http, modrinth, "GOODMODA", f"GOODV00{nr}", "Good Mod")],
                {"overrides/config/a.txt": f"v{nr}", **{f"overrides/mods/{name}": text for name, text in own.items()}})
        return f"PACKV00{nr}"
    m.next = next_one
    return m


def own(m) -> dict[str, str]:
    return {p.name: p.read_text() for p in m.mods_dir.iterdir() if p.name.startswith("core")}


def friends(m) -> list[str]:
    return sorted(x["name"] for x in PackBuilder(m).build("mc.example.com")["mods"])


NEXT = pytest.mark.parametrize("name, text", [("core-1.0.jar", "core 1"), ("core-1.0.jar", "core 2"), ("core-1.1.jar", "core 2")],
                               ids=["same file", "same name", "another name"])


@NEXT
def test_one_you_switched_off_stays_off(pack, name, text):
    m = pack
    m.set_jar("core-1.0.jar", "disable")
    what = packupdate.preview(m, m.next({name: text}))
    assert (what["kept_off"], what["kept_removed"]) == ([name], [])
    said = packupdate.run(daemon_of(m), "PACKV002")
    assert own(m) == {f"{name}.disabled": text} and f"switched off as before: {name}" in said.splitlines()
    packupdate.run(daemon_of(m), m.next({"core-1.2.jar": "core 3"}, 3))
    assert own(m) == {"core-1.2.jar.disabled": "core 3"}  # (and with the one after it)
    assert not m.disabled_jars() == [] and m.set_jar("core-1.2.jar", "enable")
    said = packupdate.run(daemon_of(m), m.next({"core-1.3.jar": "core 4"}, 4))
    assert own(m) == {"core-1.3.jar": "core 4"} and "as before" not in said  # (on again: it's as any other)


@pytest.mark.parametrize("had, comes, same", [
    ("core-1.0.jar", "core-1.1.jar", True), ("[1.21.1] core-1.0.jar", "[1.21.4] core-1.1.jar", True), ("Core_v1.jar", "core_v2.jar", True),
    ("core-mc1.21.1-1.0.jar", "core-1.21.4-1.1.jar", True), ("1.21.1-core-0.5a.jar", "1.21.1-core-0.5b.jar", True),
    ("[1.21.1] foo-1.0.jar", "[1.21.1] bar-1.0.jar", False), ("1.21-foo-1.0.jar", "1.21-bar-1.1.jar", False),
    ("core-1.0-api.jar", "core-1.1.jar", False), ("core-1.0.jar", "core-2-1.1.jar", False), ("core3d-1.0.jar", "core2d-1.0.jar", False),
    ("1.0.jar", "1.1.jar", False), ("core-1.0.jar", "corelib-1.1.jar", False)])
@pytest.mark.parametrize("how", ["disable", "remove"])
def test_only_the_same_file_in_another_version_is_taken_for_it(pack, had, comes, same, how):
    m = pack
    packupdate.run(daemon_of(m), m.next({had: "one"}))
    m.set_jar(had, how)
    what = packupdate.preview(m, m.next({comes: "two"}, 3))
    assert what["kept_off"] + what["kept_removed"] == ([comes] if same else [])
    packupdate.run(daemon_of(m), "PACKV003")
    assert (m.mods_dir / comes).is_file() != same  # (when it isn't sure, the pack's file comes in)


@NEXT
def test_one_you_removed_stays_out(pack, name, text):
    m = pack
    m.set_jar("core-1.0.jar", "remove")
    what = packupdate.preview(m, m.next({name: text}))
    assert (what["kept_off"], what["kept_removed"]) == ([], [name])
    said = packupdate.run(daemon_of(m), "PACKV002")
    assert own(m) == {} and f"left out as before: {name}" in said.splitlines()
    packupdate.run(daemon_of(m), m.next({"core-1.2.jar": "core 3"}, 3))
    assert own(m) == {}


def test_what_you_left_as_it_is_and_what_is_new_come_in(pack):
    m = pack
    what = packupdate.preview(m, m.next({"core-1.1.jar": "core 2", "corelib-1.0.jar": "lib"}))
    assert (what["kept_off"], what["kept_removed"]) == ([], [])
    assert "as before" not in packupdate.run(daemon_of(m), "PACKV002")
    assert own(m) == {"core-1.1.jar": "core 2", "corelib-1.0.jar": "lib"}


def test_one_you_changed_and_switched_off_stays_yours(pack):
    m = pack
    (m.mods_dir / "core-1.0.jar").write_text("mine")
    m.set_jar("core-1.0.jar", "disable")
    said = packupdate.run(daemon_of(m), m.next({"core-1.0.jar": "core 2"}))
    assert own(m) == {"core-1.0.jar.disabled": "mine"} and "kept your changes to mods/core-1.0.jar" in said
    packupdate.run(daemon_of(m), m.next({"core-1.2.jar": "core 3"}, 3))
    assert own(m) == {"core-1.0.jar.disabled": "mine", "core-1.2.jar.disabled": "core 3"}


@pytest.mark.parametrize("how", ["disable", "remove"])
def test_an_update_that_fails_leaves_it_so(pack, monkeypatch, how):
    m, start = pack, pack.start_server
    m.set_jar("core-1.0.jar", how)
    before = own(m)

    def stops(lock=None):
        if lock is not None:
            raise RuntimeError("it stopped")
        return start()
    monkeypatch.setattr(m, "start_server", stops)
    with pytest.raises(modpack.ModpackError, match="rolled back"):
        packupdate.run(daemon_of(m), m.next({"core-1.1.jar": "core 2"}))
    assert own(m) == before
    monkeypatch.undo()
    packupdate.run(daemon_of(m), "PACKV002")
    assert own(m) == ({"core-1.1.jar.disabled": "core 2"} if how == "disable" else {})


def test_the_file_friends_have_of_one_thats_off_the_server_stays(pack):
    """It stopped the server, so it was moved to friends' own files: the pack's new one doesn't come to them."""
    m, theirs = pack, client_dir(pack.config)
    theirs.mkdir(parents=True, exist_ok=True)
    (m.mods_dir / "core-1.0.jar").rename(theirs / "core-1.0.jar")
    packupdate.run(daemon_of(m), m.next({"core-1.1.jar": "core 2"}))
    assert own(m) == {} and [p.name for p in theirs.glob("*.jar")] == ["core-1.0.jar"]


def test_the_question_names_friends_mods(pack):
    what = packupdate.preview(pack, pack.next({}))
    assert (what["removed"], what["friends_removed"]) == (["Shiny Mod"], ["Mini Map"])


def test_the_question_names_a_curseforge_packs_mods_for_friends(pack, http, monkeypatch):
    m = pack
    monkeypatch.setenv("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", "test-key")
    m.reload_config()
    http.posts[f"{cf.API}/mods"] = lambda body: {"data": [{"id": 77, "name": "Mini Map"} for i in body["modIds"] if i == 77]}
    assert packupdate._names(m, ["curseforge:77", "curseforge:78"]).get("curseforge:77") == "Mini Map"


@pytest.mark.parametrize("off", [True, False], ids=["off the server", "not started since"])
def test_one_you_moved_to_players_goes_for_friends_too(pack, off):
    m = pack
    sides.set_side(m, SHINY, "players")
    m.took_off(SHINY)
    if off:
        assert update(m).ok and not list(m.mods_dir.glob("Shiny*"))
    assert "Shiny Mod" in friends(m)
    what = packupdate.preview(m, m.next({}))
    assert what["removed"] == [] and sorted(what["friends_removed"]) == ["Mini Map", "Shiny Mod"]
    packupdate.run(daemon_of(m), "PACKV002")
    assert friends(m) == ["Good Mod"] and not list(m.mods_dir.glob("Shiny*"))
    assert SHINY not in m.config.pins and m.config.client.only == [] and m.config.client.mods == []


def test_one_you_moved_to_players_stays_there_when_the_update_fails(pack, monkeypatch):
    m, start = pack, pack.start_server
    sides.set_side(m, SHINY, "players")
    m.took_off(SHINY)
    assert update(m).ok
    before = (sorted(m.config.client.mods), m.config.client.only, dict(m.config.pins), friends(m))

    def stops(lock=None):
        if lock is not None:
            m.config.path.write_text(m.config.path.read_text() + "\n# set meanwhile\n")
            raise RuntimeError("it stopped")
        return start()
    monkeypatch.setattr(m, "start_server", stops)
    with pytest.raises(modpack.ModpackError, match="rolled back"):
        packupdate.run(daemon_of(m), m.next({}))
    assert (sorted(m.config.client.mods), m.config.client.only, dict(m.config.pins), friends(m)) == before
