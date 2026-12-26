"""A restore puts a mod back that isn't in the settings any more, or a file that may be the owner's own build of a listed
mod: the first start took the one off again, and the first update check deleted the other (#702)."""

import json
from types import SimpleNamespace

import pytest

from craft_conductor import backup, cli, config as configmod, lock as lockmod, modpack, ownfiles, packupdate, sides, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon

from test_manager import manager, update
from test_own_files import busy_pack  # noqa: F401 (the fixture)
from test_pack_update import build, daemon_of, publish
from test_restore_what_is_there import BOTH, mod, newer, restore, server  # noqa: F401 (the fixture)

SAID = "Not in the server's mod list, so kept but not updated by itself: "
MAYBE = "Maybe a file of your own, so kept but switched off: "


def jars(m) -> list[str]:
    return sorted(p.name for p in m.mods_dir.iterdir())


def start(m) -> str:
    d = Daemon(m, autostart=False)
    said = d.start_server()
    d.stop_server()
    return said


def make(m, details: str, label="then"):
    """A backup: with its details, without them, or without but another one's know the files."""
    archive = backup.create(m.server_dir, m.config.backups.dir, label, [])
    if details != "alone":
        other = archive if details == "with details" else backup.create(m.server_dir, m.config.backups.dir, "other", [])
        snapshots.record(other, m)
    return archive


def only(m, archive) -> None:
    for path in m.config.backups.dir.glob("*"):
        if not path.name.startswith(archive.name.removesuffix(".tar.gz")):
            path.unlink()


def by_hand(m) -> None:
    configmod.set_value(m.config.path, "updates", "auto_upgrade", "false")
    m.reload_config()
    assert not m.config.updates.auto_upgrade


@pytest.fixture
def bee(server, modrinth):  # noqa: F811
    """The server has a second mod, which needs a library."""
    m = server
    modrinth.project("LIB", "beelib", "Bee Library")
    modrinth.version("LIB", "1.0", ["1.21.1"], content=mod("1.0", "beelib"))
    modrinth.project("BEE", "bee", "Bee Mod")
    modrinth.version("BEE", "1.0", ["1.21.1"], deps=["LIB"], content=mod("1.0", "bee"))
    configmod.append_mod(m.config.path, ModSpec("modrinth", "bee"))
    m.reload_config()
    assert update(m).ok and jars(m) == ["AAA-1.0.jar", "BEE-1.0.jar", "LIB-1.0.jar"]
    return m


ALL = ["AAA-1.0.jar", "BEE-1.0.jar", "LIB-1.0.jar"]
WAYS = [("command", "with details"), ("command", "another's"), ("command", "alone"), ("page", "another's"), ("page", "alone")]


@pytest.mark.parametrize("updates", ["by itself", "by hand"])
@pytest.mark.parametrize("how, details", WAYS)
def test_a_mod_that_was_removed_since_stays(bee, how, details, updates, capsys):
    m = bee
    if updates == "by hand":
        by_hand(m)
    archive = make(m, details)
    configmod.remove_mod(m.config.path, "modrinth", "bee")
    m.reload_config()
    start(m)
    assert jars(m) == ["AAA-1.0.jar"]
    if details == "alone":
        only(m, archive)
    m.lock.needed = m.lock.taken_off = ["modrinth:BEE"]  # (as after a start that failed without it)
    said = restore(m, archive, how, capsys)
    # (what no details know was a file of the owner's already: there's nothing to say)
    assert (SAID + "BEE-1.0.jar, LIB-1.0.jar" in said.splitlines()) == (details != "alone"), said
    assert SAID not in said or details != "alone"
    assert [x.filename for x in m.lock.mods] == ["AAA-1.0.jar"]
    assert lockmod.load(m.config.root).to_dict() == m.lock.to_dict()
    if details != "alone":
        assert m.lock.needed == m.lock.taken_off == []
    assert ownfiles.own_files(m) == ["mods/BEE-1.0.jar", "mods/LIB-1.0.jar"]
    start(m)
    assert jars(m) == ALL
    for _ in range(2):
        Daemon(m, autostart=False).check_for_updates(force=True)
        start(m)
        assert jars(m) == ALL and [x.filename for x in m.lock.mods] == ["AAA-1.0.jar"]


def test_the_page_with_details_puts_the_settings_back_too(bee):
    m = bee
    archive = make(m, "with details")
    configmod.remove_mod(m.config.path, "modrinth", "bee")
    m.reload_config()
    start(m)
    assert SAID not in snapshots.roll_back(archive, m)
    start(m)
    assert jars(m) == ALL and len(m.lock.mods) == 3


@pytest.mark.parametrize("how, details", WAYS[:2] + WAYS[3:4])
def test_a_library_that_another_mod_needs_is_no_file_of_the_owners(bee, modrinth, how, details, capsys):
    """Its own line in the list is gone, and a listed mod still needs it."""
    m = bee
    configmod.append_mod(m.config.path, ModSpec("modrinth", "beelib"))
    m.reload_config()
    update(m)
    archive = make(m, details)
    configmod.remove_mod(m.config.path, "modrinth", "beelib")
    m.reload_config()
    assert SAID not in restore(m, archive, how, capsys)
    start(m)
    assert jars(m) == ALL and len(m.lock.mods) == 3 and ownfiles.own_files(m) == []


@pytest.mark.parametrize("version", ["1.0", "2.0"])
@pytest.mark.parametrize("how, details", WAYS[:2] + WAYS[3:4])
def test_a_mod_that_is_put_on_the_list_again(bee, modrinth, how, details, version, capsys):
    """Its file is the listed mod's again; for a newer build it makes room."""
    m = bee
    archive = make(m, details)
    configmod.remove_mod(m.config.path, "modrinth", "bee")
    m.reload_config()
    start(m)
    restore(m, archive, how, capsys)
    if version == "2.0":
        modrinth.version("BEE", "2.0", ["1.21.1"], deps=["LIB"], content=mod("2.0", "bee"))
    configmod.append_mod(m.config.path, ModSpec("modrinth", "bee"))
    m.reload_config()
    result = update(m)
    assert result.ok and (MAYBE + "BEE-1.0.jar" in result.text.splitlines()) == (version == "2.0")
    assert jars(m) == (ALL if version == "1.0" else ["AAA-1.0.jar", "BEE-1.0.jar.disabled", "BEE-2.0.jar", "LIB-1.0.jar"])
    assert len(m.lock.mods) == 3


@pytest.mark.parametrize("how, details", WAYS)
def test_a_mod_that_was_moved_to_players_since(bee, how, details, capsys):
    """It stays on the server, and friends get it as they did before the restore."""
    from craft_conductor import clientpack
    m = bee
    archive = make(m, details)
    sides.set_side(m, "modrinth:BEE", "players")
    start(m)
    assert "BEE-1.0.jar" not in jars(m)

    def friends() -> set:
        got = clientpack.players_mods(m, m.lock.mods, "1.21.1", "0.16.0", 21)
        return {x["filename"] for x in got["mods"]}
    before, players = friends(), [x.key for x in m.lock.players]
    assert "BEE-1.0.jar" in before
    if details == "alone":
        only(m, archive)
    said = restore(m, archive, how, capsys)
    assert (SAID in said) == (details != "alone")
    assert friends() == before and [x.key for x in m.lock.players] == players
    start(m)
    assert "BEE-1.0.jar" in jars(m) and friends() == before
    Daemon(m, autostart=False).check_for_updates(force=True)
    start(m)
    assert "BEE-1.0.jar" in jars(m) and friends() == before


@pytest.fixture
def mine(server):  # noqa: F811
    """A backup without details, with the owner's own build of the mod that's on the list now, and nothing else knows it."""
    m = server
    (m.mods_dir / "AAA-1.0.jar").unlink()
    (m.mods_dir / "Good-mine.jar").write_bytes(mod("1.0-mine"))
    archive = backup.create(m.server_dir, m.config.backups.dir, "old", [])
    (m.mods_dir / "Good-mine.jar").unlink()
    (m.mods_dir / "AAA-1.0.jar").write_bytes(mod("1.0"))
    m.lock.mods[0].sha1 = ownfiles.sha1_file(m.mods_dir / "AAA-1.0.jar")
    return m, archive


@pytest.mark.parametrize("how", ["page", "command"])
def test_the_owners_own_build_is_never_deleted(mine, how, capsys):
    m, archive = mine
    restore(m, archive, how, capsys)
    assert jars(m) == ["Good-mine.jar"] and m.lock.mods == []
    by_hand(m)
    start(m)  # (it's on until the listed one goes in)
    assert jars(m) == ["Good-mine.jar"] and ownfiles.own_files(m) == ["mods/Good-mine.jar"]
    result = update(m)
    assert result.ok and MAYBE + "Good-mine.jar" in result.text.splitlines()
    assert jars(m) == ["AAA-1.0.jar", "Good-mine.jar.disabled"]
    assert ownfiles.own_files(m) == ["mods/Good-mine.jar.disabled"]
    newer(m)
    assert jars(m) == ["AAA-2.0.jar", "Good-mine.jar.disabled"]


def test_a_start_that_updates_says_that_the_owners_own_build_is_off(mine):
    m, archive = mine
    snapshots.roll_back(archive, m)
    assert start(m).splitlines() == ["updated and started", MAYBE + "Good-mine.jar"]
    assert jars(m) == ["AAA-1.0.jar", "Good-mine.jar.disabled"]


def test_the_owners_own_build_after_an_update_that_is_undone(mine, monkeypatch):
    m, archive = mine
    snapshots.roll_back(archive, m)
    with monkeypatch.context() as patch:
        def fails(*a, **k):
            assert jars(m) == ["AAA-1.0.jar", "Good-mine.jar.disabled"]
            raise RuntimeError("it didn't start")
        patch.setattr(m, "start_server", fails)
        decision, _ = m.check()
        result = m.apply(decision.plan)
        assert not result.ok and "Good-mine" not in result.text, result.text
    assert jars(m) == ["Good-mine.jar"]
    m.lock.failed_plans.clear()
    assert MAYBE + "Good-mine.jar" in update(m).text
    assert jars(m) == ["AAA-1.0.jar", "Good-mine.jar.disabled"]


def test_the_owners_own_build_after_an_update_that_was_cut_off(mine, monkeypatch):
    m, archive = mine
    snapshots.roll_back(archive, m)

    class Off(BaseException):
        pass

    def off(*a, **k):
        raise Off
    with monkeypatch.context() as patch:
        patch.setattr(m, "start_server", off)
        with pytest.raises(Off):
            update(m)
    assert jars(m) == ["AAA-1.0.jar", "Good-mine.jar.disabled"]
    m.recover()
    assert jars(m) == ["Good-mine.jar"]
    m.lock.failed_plans.clear()
    assert update(m).maybe == ["Good-mine.jar.disabled"] and jars(m) == ["AAA-1.0.jar", "Good-mine.jar.disabled"]


def test_the_owners_own_build_restored_twice(mine):
    m, archive = mine
    snapshots.roll_back(archive, m)
    snapshots.roll_back(archive, m)
    assert update(m).maybe == ["Good-mine.jar.disabled"] and jars(m) == ["AAA-1.0.jar", "Good-mine.jar.disabled"]


def test_the_owners_own_build_and_a_mod_that_is_taken_off_the_list(mine):
    """Nothing goes in for it then, so it stays on."""
    m, archive = mine
    snapshots.roll_back(archive, m)
    configmod.remove_mod(m.config.path, "modrinth", "goodmod")
    m.reload_config()
    Daemon(m, autostart=False).check_for_updates(force=True)
    start(m)
    assert jars(m) == ["Good-mine.jar"]


@pytest.mark.parametrize("newer_too", ["its own files", "its mods too"])
@pytest.mark.parametrize("how, details", WAYS)
def test_a_modpacks_own_mods_are_on_after_its_next_update(make_config, http, modrinth, monkeypatch, how, details, newer_too, capsys):
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    core, off = {"overrides/mods/core.jar": "the pack's core"}, {"overrides/mods/off.jar": "the pack's other one"}
    publish(http, "PACKN001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good], {**core, **off})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKN001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    monkeypatch.setattr(cli, "running_pid", lambda m: None)
    monkeypatch.setattr(cli, "_server_port_open", lambda m: False)
    monkeypatch.setattr(cli, "_manager", lambda args: m)
    (m.mods_dir / "off.jar").rename(m.mods_dir / "off.jar.disabled")  # (the owner did)
    archive = make(m, details)
    if details == "alone":
        only(m, archive)
    assert SAID not in restore(m, archive, how, capsys) and "core.jar" in jars(m)
    more = [build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")] if "too" in newer_too else []
    publish(http, "PACKN002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [good, *more], {
        **core, **off, "overrides/mods/core.jar": "the pack's newer core", "overrides/config/a.txt": "two"})
    said = packupdate.run(daemon_of(m), "PACKN002")
    assert "Updated the pack" in said and MAYBE not in said
    assert (m.mods_dir / "core.jar").read_text() == "the pack's newer core"
    assert [x for x in jars(m) if x.endswith(".disabled")] == ["off.jar.disabled"]
    assert len(m.lock.mods) == 1 + len(more)


def test_a_pack_update_says_which_file_it_switched_off(make_config, http, modrinth):
    good = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod")
    publish(http, "PACKN001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good], {})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKN001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    name = m.lock.mods[0].filename
    (m.mods_dir / "Good-mine.jar").write_bytes(mod("mine"))
    sha1 = ownfiles.sha1_file(m.mods_dir / "Good-mine.jar")
    ownfiles.replace(m, {}, maybe={"Good-mine.jar": (sha1, "modrinth:GOODMODA")})
    publish(http, "PACKN002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [good, build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")], {})
    said = packupdate.run(daemon_of(m), "PACKN002")
    assert MAYBE + "Good-mine.jar" in said.splitlines()
    assert "Good-mine.jar.disabled" in jars(m) and name in jars(m)


def test_a_damaged_mark_is_no_mark(server):  # noqa: F811
    m = server
    note = m.config.state_dir / ownfiles.NOTE
    for maybe in ([], {"a.jar": 1}, {"a.jar": ["x"]}, "x", None):
        note.write_text(json.dumps({"mods": {}, "pack": {}, "maybe": maybe}), encoding="utf-8")
        assert ownfiles.maybe_yours(m) == {} and ownfiles.other_builds(m, SimpleNamespace(mods=m.lock.mods)) == []


@pytest.mark.parametrize("how, details", WAYS)
def test_a_modpacks_mod_that_was_removed_since_stays(make_config, http, modrinth, monkeypatch, how, details, capsys):
    """Also with the pack's next version, which leaves it out as before."""
    mods = [build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "BEEMODAA", "BEEV0001", "Bee Mod")]
    publish(http, "PACKN001", "Test Pack 1.0", "2026-01-01T00:00:00Z", mods, {"overrides/mods/core.jar": "core"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKN001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    monkeypatch.setattr(cli, "running_pid", lambda m: None)
    monkeypatch.setattr(cli, "_server_port_open", lambda m: False)
    monkeypatch.setattr(cli, "_manager", lambda args: m)
    archive, there = make(m, details), jars(m)
    assert configmod.remove_mod(m.config.path, "modrinth", "BEEMODAA")
    m.reload_config()
    start(m)
    assert jars(m) == there[1:]
    if details == "alone":
        only(m, archive)
    assert (SAID + there[0] in restore(m, archive, how, capsys).splitlines()) == (details != "alone")
    start(m)
    Daemon(m, autostart=False).check_for_updates(force=True)
    start(m)
    assert jars(m) == there
    more = build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")
    publish(http, "PACKN002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [*mods, more], {"overrides/mods/core.jar": "core 2"})
    assert "left out as before: Bee Mod" in packupdate.run(daemon_of(m), "PACKN002")
    start(m)
    assert jars(m) == sorted([*there, "NewMod-NEWV0001.jar"]) and (m.mods_dir / "core.jar").read_text() == "core 2"


@pytest.mark.parametrize("how, details", [("an older backup is put back", "with details"), ("an older backup is put back", "alone"),
                                          ("an older backup is put back on the page", "alone")])
def test_a_pack_update_that_was_cut_off_and_a_backup_with_other_mods(busy_pack, how, details):  # noqa: F811
    """It counted as finished, since the list of what's installed was another one by then; and the mods were judged by the
    new version's settings, which don't hold."""
    m, go = busy_pack
    older = backup.list_backups(m.config.backups.dir)[-1]
    if details == "with details":
        snapshots.record(older, m)
    configmod.append_mod(m.config.path, ModSpec("modrinth", "other"))
    m.reload_config()
    assert update(m).ok and "OTHERMOD-1.0.jar" in jars(m)
    was, record = configmod.read_text(m.config.path), packupdate.load_state(m.config.root)
    said = go(how, lambda m: None)
    assert "Craft Conductor was stopped while it updated the modpack to Test Pack 1.2: update the pack again" in said
    assert SAID not in said and configmod.read_text(m.config.path) == was and packupdate.load_state(m.config.root) == record
    assert "OTHERMOD-1.0.jar" not in jars(m)
