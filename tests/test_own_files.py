"""Which mod files are the owner's own (ownfiles.py): never one that an update or an install put there, also when it was cut
off or couldn't be undone (#595). A roll back kept such a file, switched off, and named it as the owner's."""

import hashlib
import io
import itertools
import json
import os
import shutil
import time
import tomllib
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import backup, clientpack, config as configmod, modpack, ownfiles, packupdate, sides, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon
from craft_conductor.http import HttpError
from craft_conductor.manager import UpgradeError

from test_hub import login
from test_manager import manager, update
from test_pack_update import build, publish


def jar(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("what.txt"), text)  # (always the same bytes)
    return out.getvalue()


class Off(BaseException):
    """The power goes: nothing after it runs, not even what puts an update back."""


@pytest.fixture
def server(make_config, http, modrinth):
    """A server with a mod and a backup, whose mod has an update that doesn't start."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    first = backup.create(m.server_dir, cfg.backups.dir, "first", [])
    snapshots.record(first, m)
    modrinth.version("AAA", "2.0", ["1.21.1"], filename="crash-AAA-2.0.jar")
    return m, first


def fresh(m, http):
    """Craft Conductor started again: only what's on disk."""
    return manager(configmod.load(m.config.root), http, ["1.21.1"])


def damaged_backups(monkeypatch):
    real = backup.create

    def create(*a, **k):
        out = real(*a, **k)
        out.write_bytes(out.read_bytes()[:200])
        return out
    monkeypatch.setattr(backup, "create", create)


def cut_off(m, monkeypatch, at="start"):
    """An update cut off once its files are in, or while its mod is being copied in ("copy")."""
    def off(*a, **k):
        raise Off
    real = shutil.copy2

    def half(src, dst, *a, **k):
        if str(dst).startswith(str(m.mods_dir)):
            real(src, dst)
            with open(dst, "rb+") as f:
                f.truncate(5)
            raise Off
        return real(src, dst, *a, **k)
    with monkeypatch.context() as mp:
        mp.setattr("craft_conductor.manager.rmtree", lambda *a, **k: None)
        if at == "copy":
            mp.setattr(shutil, "copy2", half)
        else:
            mp.setattr(m, "start_server", off)
        with pytest.raises(Off):
            update(m)
    assert m.journal_path.exists() and (m.mods_dir / "crash-AAA-2.0.jar").exists() and (m.staging_dir / "mods").is_dir()


def mods(m) -> dict:
    return {p.name: p.read_bytes() for p in m.mods_dir.glob("*.jar*")}


def roll_back(archive, m, own=()) -> None:
    """Back to ``archive``: only the owner's own files ``own`` are kept, and named."""
    message = snapshots.roll_back(archive, m)
    assert "AAA" not in message and ("kept but switched off: " + ", ".join(own) in message if own else "kept but" not in message), message
    assert sorted(mods(m)) == sorted(["AAA-1.0.jar", *(x + ".disabled" for x in own)])
    assert not (m.config.state_dir / ownfiles.NOTE).exists() and not m.journal_path.exists()


def test_an_update_whose_own_backup_is_damaged(server, http, monkeypatch):
    m, first = server
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    with monkeypatch.context() as mp:
        damaged_backups(mp)
        assert "Putting the backup" in update(m).message
    assert "crash-AAA-2.0.jar" in mods(m)
    now = fresh(m, http)
    with pytest.raises(Exception, match="back failed"):
        now.recover()
    now.set_jar("crash-AAA-2.0.jar", "disable")  # (switched off on the Mods page: still the update's)
    assert ownfiles.own_files(now) == ["mods/Mine.jar"]
    roll_back(first, now, ["Mine.jar"])


@pytest.mark.parametrize("at", ["start", "copy"])
@pytest.mark.parametrize("version", ["this one", "0.31.4"])
def test_an_update_that_was_cut_off(server, http, monkeypatch, at, version):
    """Rolled back before the server is started again, and once the start said that the update's backup is gone."""
    m, first = server
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    cut_off(m, monkeypatch, at)
    note = m.config.state_dir / ownfiles.NOTE
    if version == "0.31.4":  # (its note doesn't know the files: the ones the update had ready tell)
        note.unlink(missing_ok=True)
    now = fresh(m, http)
    assert ownfiles.own_files(now) == ["mods/Mine.jar"]
    for archive in backup.list_backups(m.config.backups.dir):
        if archive != first:
            archive.unlink()
    assert "is gone" in now.recover() and not now.journal_path.exists() and not now.staging_dir.exists()
    roll_back(first, fresh(m, http), ["Mine.jar"])


def test_a_note_of_an_older_version_that_cant_tell_keeps_the_files(server, http, monkeypatch):
    """0.31.4 removed the files it had ready when putting the backup back failed: nothing says whose the new file is,
    so it's kept, as one of the owner's would be."""
    m, first = server
    with monkeypatch.context() as mp:
        damaged_backups(mp)
        update(m)
    (m.config.state_dir / ownfiles.NOTE).unlink(missing_ok=True)
    now = fresh(m, http)
    assert "crash-AAA-2.0.jar" in snapshots.roll_back(first, now)
    assert sorted(mods(now)) == ["AAA-1.0.jar", "crash-AAA-2.0.jar.disabled"]


def test_your_own_file_stays_yours_whatever_an_update_brings(server, http, modrinth, monkeypatch):
    m, first = server
    same = m.http.files[next(u for u in m.http.files if u.endswith("crash-AAA-2.0.jar"))]
    for name in ("crash-AAA-2.0.jar", "crash-AAA-2.0.jar.disabled"):  # (the very file, put there by hand before)
        (m.mods_dir / name).write_bytes(same)
        with monkeypatch.context() as mp:
            damaged_backups(mp)
            assert not update(m).ok
        assert "crash-AAA-2.0.jar" in snapshots.roll_back(first, fresh(m, http))
        for path in m.mods_dir.glob("crash*"):
            path.unlink()
        m = fresh(m, http)
        m.lock.failed_plans.clear()
    # Another one put under that name after the update was given up.
    with monkeypatch.context() as mp:
        damaged_backups(mp)
        assert not update(m).ok
    (m.mods_dir / "crash-AAA-2.0.jar").write_bytes(jar("my own build"))
    assert ownfiles.own_files(fresh(m, http)) == ["mods/crash-AAA-2.0.jar"]


def test_nothing_stays_noted_once_an_update_is_done_or_put_back(server, http, modrinth):
    m, first = server
    note = m.config.state_dir / ownfiles.NOTE
    assert not note.exists()
    assert "rolled back" in update(m).message and not note.exists()
    modrinth.version("AAA", "3.0", ["1.21.1"])
    assert update(m).ok and not note.exists() and "AAA-3.0.jar" in mods(m)
    three = mods(m)["AAA-3.0.jar"]
    roll_back(first, m)
    (m.mods_dir / "AAA-3.0.jar").write_bytes(three)  # (put there by hand: the owner's now)
    assert ownfiles.own_files(m) == ["mods/AAA-3.0.jar"]
    for damage in ("", "[]", "{", '{"AAA-3.0.jar": null}'):  # (a note that can't be read never costs a file of the owner's)
        note.write_text(damage)
        (m.mods_dir / "AAA-3.0.jar").write_bytes(jar("mine"))
        assert ownfiles.own_files(m) == ["mods/AAA-3.0.jar"]


def test_the_mods_a_backup_brings_back_on_the_command_line(server, http, modrinth):
    """`craft-conductor restore` leaves the mod list as it is: the older mod files it brings back aren't the owner's."""
    m, first = server
    modrinth.version("AAA", "3.0", ["1.21.1"])
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    assert update(m).ok
    second = backup.create(m.server_dir, m.config.backups.dir, "second", [])
    snapshots.record(second, m)
    _, said = snapshots.restore_files(first, m)
    m.forget_interrupted_update()
    assert sorted(mods(m)) == ["AAA-1.0.jar", "Mine.jar.disabled"] and said.endswith(": Mine.jar")
    now = fresh(m, http)
    assert ownfiles.own_files(now) == ["mods/Mine.jar.disabled"]
    assert "kept but" not in snapshots.roll_back(second, now)
    assert sorted(mods(now)) == ["AAA-3.0.jar", "Mine.jar"]


@pytest.mark.parametrize("with_mods", [True, False], ids=["with its mods", "only its own files"])
def test_a_pack_update_that_couldnt_be_put_back(make_config, http, modrinth, monkeypatch, with_mods):
    """A modpack's own mod files (its maker's, not from a mod site) go in with its update."""
    one = build(http, modrinth, "AMODAAAA", "AV000001", "A Mod")
    publish(http, "PACKO001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [one], {"overrides/mods/Packs-1.jar": "pack 1"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    first = backup.create(m.server_dir, m.config.backups.dir, "first", [])
    snapshots.record(first, m)
    (m.mods_dir / "Late.jar").write_bytes(jar("late"))
    before = mods(m)

    crash = [build(http, modrinth, "CRASHMOD", "CRASHV01", "crash")] if with_mods else []
    publish(http, "PACKO002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [one, *crash],
            {"overrides/mods/Packs-2.jar": "pack 2", "overrides/config/z.txt": "z"})
    d = SimpleNamespace(m=m, proc=None, want_running=False, last_check=None)
    real = packupdate.Change.write

    def write(self):
        real(self)
        if not with_mods:
            raise OSError("the disk is full")
    with monkeypatch.context() as mp:
        mp.setattr(packupdate.Change, "write", write)
        with pytest.raises(Exception):
            packupdate.run(d, "PACKO002")
        assert mods(m) == before and not (m.config.state_dir / ownfiles.NOTE).exists()  # (put back: nothing left)
        damaged_backups(mp)
        m.lock.failed_plans.clear()
        with pytest.raises(Exception):
            packupdate.run(d, "PACKO002")
    assert "Packs-2.jar" in mods(m) and "Packs-1.jar" not in mods(m)
    # The next ordinary update takes out what this left of a mod's, and nothing of the pack's own.
    assert [x.name for x in ownfiles.left_behind(m)] == (["crash-CRASHV01.jar"] if with_mods else [])
    now = fresh(m, http)
    message = snapshots.roll_back(first, now)
    assert message.endswith("kept but switched off: Late.jar"), message
    assert sorted(mods(now)) == ["A-Mod-AV000001.jar" if "A-Mod-AV000001.jar" in before else "AMod-AV000001.jar",
                                 "Late.jar.disabled", "Mine.jar", "Packs-1.jar"]
    # Done, the new files are the pack's by its record.
    publish(http, "PACKO003", "Test Pack 1.2", "2026-03-01T00:00:00Z", [one], {"overrides/mods/Packs-3.jar": "pack 3"})
    d.m = now
    assert packupdate.run(d, "PACKO003").startswith("Updated the pack to Test Pack 1.2")
    assert not (now.config.state_dir / ownfiles.NOTE).exists() and "mods/Packs-3.jar" not in ownfiles.own_files(now)


def test_an_install_that_was_cut_off_with_nothing_to_put_back(make_config, http, modrinth, monkeypatch):
    """The first install into an empty folder has no backup: what it left there is still not the owner's."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "2.0", ["1.21.1"], filename="crash-AAA-2.0.jar")
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    real = m._swap

    def install(ends) -> None:
        def swap(*a):
            real(*a)
            raise ends
        shutil.rmtree(m.server_dir)
        with monkeypatch.context() as mp:
            mp.setattr(m, "_swap", swap)
            m.apply(m.check(retry_failed=True)[0].plan, verify=False)
    install(OSError("the disk is full"))
    assert "crash-AAA-2.0.jar" in mods(m) and ownfiles.own_files(m) == [] and not m.journal_path.exists()
    with pytest.raises(Off):
        install(Off())
    now = fresh(m, http)
    assert "starts again" in now.recover() and ownfiles.own_files(now) == []
    assert now.unmanaged_jars() == ["crash-AAA-2.0.jar"]
    # Removed on the Mods page and put there again by hand, it's the owner's.
    same = mods(now)["crash-AAA-2.0.jar"]
    now.set_jar("crash-AAA-2.0.jar", "remove")
    (now.mods_dir / "crash-AAA-2.0.jar").write_bytes(same)
    assert ownfiles.own_files(now) == ["mods/crash-AAA-2.0.jar"]


def test_a_backup_without_the_mods_put_back(server, http, modrinth):
    """The mod list goes back, the mod files don't: the newer ones there are still not the owner's."""
    m, first = server
    configmod.set_value(m.config.path, "backups", "include", '["world"]')
    m.reload_config()
    assert "created" in Daemon(m, autostart=False).backup_now("then")
    small = backup.list_backups(m.config.backups.dir)[-1]
    modrinth.version("AAA", "3.0", ["1.21.1"])
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    assert update(m).ok
    snapshots.roll_back(small, m)
    assert sorted(mods(m)) == ["AAA-3.0.jar", "Mine.jar"] and [x.filename for x in m.lock.mods] == ["AAA-1.0.jar"]
    assert ownfiles.own_files(fresh(m, http)) == ["mods/Mine.jar"]
    roll_back(first, m, ["Mine.jar"])


# ------------------------------------------------- your own file and an update that's cut off, fails, or works

SINCE = "\nAdded since the update began, so kept but switched off: "
SAME_NAME = "\nSame file name as the update's, so kept but switched off: "


@pytest.mark.parametrize("by", ["the next start", "an update"])
def test_your_own_file_put_there_after_an_update_was_cut_off(server, http, monkeypatch, by):
    """The backup put back hasn't got it: it was gone for good, and nothing said so."""
    m, first = server
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    cut_off(m, monkeypatch)
    (m.mods_dir / "Late.jar").write_bytes(jar("late"))
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine, a newer build"))
    now = fresh(m, http)
    now.recover() if by == "the next start" else update(now)
    assert mods(now) == {"AAA-1.0.jar": b"AAA 1.0", "Mine.jar": jar("mine"), "Late.jar.disabled": jar("late"),
                         "Mine (2).jar.disabled": jar("mine, a newer build")}
    message = now.recovered["message"]
    assert message.endswith(" was put back." + SINCE + "Late.jar, Mine (2).jar"), message
    assert not (now.config.state_dir / ownfiles.NOTE).exists() and now.recover() is None


def test_another_file_put_in_a_mods_place_after_an_update_was_cut_off(server, http, monkeypatch):
    """The update had taken the mod's old file out. (Half of a mod's file, from the cut, isn't the owner's.)"""
    m, first = server
    cut_off(m, monkeypatch)
    old = m.mods_dir / "AAA-1.0.jar"
    assert not old.exists()
    old.write_bytes(jar("my own build of it"))
    now = fresh(m, http)
    now.recover()
    assert mods(now) == {"AAA-1.0.jar": b"AAA 1.0", "AAA-1.0 (2).jar.disabled": jar("my own build of it")}
    assert now.recovered["message"].endswith(SINCE + "AAA-1.0 (2).jar")
    now.lock.failed_plans.clear()
    cut_off(now, monkeypatch)
    old.write_bytes(jar("half of it")[:20])
    now = fresh(m, http)
    now.recover()
    assert "kept" not in now.recovered["message"] and len(mods(now)) == 2


def test_an_update_that_was_cut_off_says_nothing_of_files_that_were_there(server, http, monkeypatch):
    m, first = server
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    (m.mods_dir / "Off.jar.disabled").write_bytes(jar("off"))
    before = mods(m)
    cut_off(m, monkeypatch, "copy")
    now = fresh(m, http)
    now.recover()
    assert mods(now) == before and now.recovered["message"].endswith(" was put back.")


def test_your_own_file_set_to_server_after_an_update_was_cut_off(server, http, monkeypatch):
    """As in a roll back, it goes back to the side it was on."""
    m, first = server
    players = m.config.root / "client-mods"
    players.mkdir()
    (players / "Mine.jar").write_bytes(jar("mine"))
    cut_off(m, monkeypatch)
    shutil.move(players / "Mine.jar", m.mods_dir / "Mine.jar")
    now = fresh(m, http)
    now.recover()
    assert (players / "Mine.jar").read_bytes() == jar("mine") and sorted(mods(now)) == ["AAA-1.0.jar"]
    assert "kept" not in now.recovered["message"]


def test_your_own_file_put_there_while_an_update_that_fails_runs(server, http, monkeypatch):
    m, first = server
    real, sent = m.start_server, []
    monkeypatch.setattr(m.notifier, "send", sent.append)

    def start(*a, **k):  # (the first start with an update can take minutes)
        (m.mods_dir / "Late.jar").write_bytes(jar("late"))
        return real(*a, **k)
    monkeypatch.setattr(m, "start_server", start)
    result = update(m)
    assert not result.ok and "rolled back" in result.message
    assert mods(m) == {"AAA-1.0.jar": b"AAA 1.0", "Late.jar.disabled": jar("late")}
    assert result.text.endswith(SINCE + "Late.jar") and sent[-1] == result.text
    m.lock.failed_plans.clear()  # (again: it's there already, so there's nothing to say)
    (m.mods_dir / "Late.jar.disabled").unlink()
    (m.mods_dir / "Late.jar").write_bytes(jar("late"))
    result = update(m)
    assert not result.ok and not result.added and mods(m)["Late.jar"] == jar("late") and len(mods(m)) == 2


@pytest.mark.parametrize("name", ["AAA-3.0.jar", "aaa-3.0.jar"])
def test_your_own_file_with_the_name_of_an_updates(server, http, modrinth, monkeypatch, name):
    """The update's file replaced it: only the backup made before the update had it, until that one went too."""
    m, first = server
    sent = []
    monkeypatch.setattr(m.notifier, "send", sent.append)
    modrinth.version("AAA", "3.0", ["1.21.1"])
    (m.mods_dir / name).write_bytes(jar("my own build"))
    other_file = not (m.mods_dir / "AAA-3.0.jar").exists()  # (Linux: aaa isn't AAA)
    result = update(m)
    assert result.ok, result.message
    there = mods(m)
    assert [x.filename for x in m.lock.mods] == ["AAA-3.0.jar"] and there.pop("AAA-3.0.jar") == b"AAA 3.0"
    if other_file:
        assert there == {name: jar("my own build")} and not result.aside
        return
    kept = name.replace(".jar", " (2).jar")
    assert there == {kept + ".disabled": jar("my own build")}
    assert result.text.endswith(SAME_NAME + kept) and sent[-1].endswith(SAME_NAME + kept)
    # Undone, it's back where it was; and it stays the owner's in a roll back.
    assert ownfiles.own_files(fresh(m, http)) == [f"mods/{kept}.disabled"]
    before = next(x for x in backup.list_backups(m.config.backups.dir) if x != first)
    assert "kept but" not in snapshots.roll_back(before, m)
    assert mods(m) == {"AAA-1.0.jar": b"AAA 1.0", name: jar("my own build")}


@pytest.mark.parametrize("ends", ["fails", "is cut off"])
def test_your_own_file_with_the_name_of_an_updates_that_doesnt_work(server, http, monkeypatch, ends):
    m, first = server
    (m.mods_dir / "crash-AAA-2.0.jar").write_bytes(b"not even a mod file")
    before = mods(m)
    if ends == "fails":
        result = update(m)
        assert not result.ok and not result.added
    else:
        cut_off(m, monkeypatch)
        assert mods(m)["crash-AAA-2.0 (2).jar.disabled"] == b"not even a mod file"
        m = fresh(m, http)
        m.recover()
        assert "kept" not in m.recovered["message"]
    assert mods(m) == before and ownfiles.own_files(m) == ["mods/crash-AAA-2.0.jar"]


def test_the_very_file_an_update_brings_is_its_own(server, http, modrinth):
    """Downloaded by hand before the update, or switched off beside it: nothing to keep, nothing to say."""
    m, first = server
    modrinth.version("AAA", "3.0", ["1.21.1"])
    (m.mods_dir / "AAA-3.0.jar").write_bytes(b"AAA 3.0")
    (m.mods_dir / "AAA-3.0.jar.disabled").write_bytes(jar("off"))
    result = update(m)
    assert result.ok and not result.aside
    assert mods(m) == {"AAA-3.0.jar": b"AAA 3.0", "AAA-3.0.jar.disabled": jar("off")}


def test_an_update_whose_mod_list_couldnt_be_saved(server, http, modrinth, monkeypatch):
    """It's undone, by the list from before it: the server had the old files and the new list."""
    from craft_conductor import lock as lockmod
    m, first = server
    modrinth.version("AAA", "3.0", ["1.21.1"])
    real, full = lockmod.save, [True]

    def save(*a, **k):
        if full:
            full.pop()
            raise OSError("the disk is full")
        return real(*a, **k)
    monkeypatch.setattr(lockmod, "save", save)
    assert not update(m).ok
    for now in (m, fresh(m, http)):
        assert mods(now) == {"AAA-1.0.jar": b"AAA 1.0"} and [x.filename for x in now.lock.mods] == ["AAA-1.0.jar"]


def test_a_left_behind_file_switched_off_and_the_same_version_again(server, http, monkeypatch):
    """The update's file is there twice then, on and off: neither is the owner's."""
    m, first = server
    with monkeypatch.context() as mp:
        damaged_backups(mp)
        assert not update(m).ok
    now = fresh(m, http)
    now.forget_interrupted_update()
    now.set_jar("crash-AAA-2.0.jar", "disable")
    now.lock.failed_plans.clear()
    monkeypatch.setattr(now, "start_server", lambda *a: SimpleNamespace(stop=lambda *a: None, running=False))
    assert update(now).ok  # (it starts this time)
    assert sorted(mods(now)) == ["crash-AAA-2.0.jar", "crash-AAA-2.0.jar.disabled"]
    now = fresh(m, http)
    now.recover()  # (each start)
    assert ownfiles.own_files(now) == []
    roll_back(first, now)


def test_a_left_behind_file_deleted_and_put_there_again_by_hand(server, http, monkeypatch):
    m, first = server
    with monkeypatch.context() as mp:
        damaged_backups(mp)
        assert not update(m).ok
    now = fresh(m, http)
    now.forget_interrupted_update()
    same = (m.mods_dir / "crash-AAA-2.0.jar").read_bytes()
    now.recover()
    assert ownfiles.own_files(now) == []  # (still there: still the update's)
    (m.mods_dir / "crash-AAA-2.0.jar").unlink()
    now = fresh(m, http)
    now.recover()
    (m.mods_dir / "crash-AAA-2.0.jar").write_bytes(same)
    assert ownfiles.own_files(fresh(m, http)) == ["mods/crash-AAA-2.0.jar"]
    assert snapshots.roll_back(first, now).endswith("switched off: crash-AAA-2.0.jar")


@pytest.mark.parametrize("with_mods", [True, False], ids=["with its mods", "only its own files"])
def test_your_own_file_and_a_pack_update(make_config, http, modrinth, monkeypatch, with_mods):
    """The same with a modpack's own mod files, which its update puts in itself."""
    one = build(http, modrinth, "AMODAAAA", "AV000001", "A Mod")
    publish(http, "PACKO001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [one], {"overrides/mods/Packs-1.jar": "pack 1"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.mods_dir / "Packs-2.jar").write_bytes(jar("mine"))
    before = mods(m)
    more = [build(http, modrinth, "BMODBBBB", "BV000001", "B Mod")] if with_mods else []
    publish(http, "PACKO002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [one, *more], {"overrides/mods/Packs-2.jar": "pack 2"})
    d = SimpleNamespace(m=m, proc=None, want_running=False, last_check=None)
    real = packupdate.Change.write

    def write(self):
        real(self)
        assert mods(m)["Packs-2.jar"] == b"pack 2"
        (m.mods_dir / "Late.jar").write_bytes(jar("late"))
        raise OSError("the disk is full")
    with monkeypatch.context() as mp:
        mp.setattr(packupdate.Change, "write", write)
        with pytest.raises(Exception, match="the disk is full") as failed:
            packupdate.run(d, "PACKO002")
    assert str(failed.value).endswith(SINCE + "Late.jar")
    assert mods(m) == {**before, "Late.jar.disabled": jar("late")}
    m.lock.failed_plans.clear()
    message = packupdate.run(d, "PACKO002")
    assert message.startswith("Updated the pack to Test Pack 1.1") and SAME_NAME + "Packs-2 (2).jar" in message, message
    there = mods(m)
    assert there["Packs-2.jar"] == b"pack 2" and there["Packs-2 (2).jar.disabled"] == jar("mine") and "Packs-1.jar" not in there
    assert sorted(ownfiles.own_files(fresh(m, http))) == ["mods/Late.jar.disabled", "mods/Packs-2 (2).jar.disabled"]


def test_what_an_update_left_behind_goes_with_the_next_one(server, http, modrinth, monkeypatch):
    """Two versions of the mod were there then, and the server didn't start (#644)."""
    m, first = server
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    with monkeypatch.context() as mp:
        damaged_backups(mp)
        assert not update(m).ok
    now = fresh(m, http)
    now.forget_interrupted_update()
    assert sorted(mods(now)) == ["Mine.jar", "crash-AAA-2.0.jar"]
    modrinth.version("AAA", "2.5", ["1.21.1"], filename="crash-AAA-2.5.jar")
    assert "rolled back" in update(now).message
    assert sorted(mods(now)) == ["Mine.jar", "crash-AAA-2.0.jar"] and ownfiles.own_files(now) == ["mods/Mine.jar"]
    modrinth.version("AAA", "3.0", ["1.21.1"])
    result = update(now)
    assert result.ok and not result.aside and sorted(mods(now)) == ["AAA-3.0.jar", "Mine.jar"]


def pack_versions(http, modrinth, same_mods: bool = False) -> None:
    """Three versions of a modpack, each with a mod, a mod file and a settings file of its own; the second also has another
    mod file. ``same_mods``: only its own files change."""
    for n, extra in ((1, {}), (2, {"overrides/mods/Extra-1.jar": "extra"}), (3, {})):
        mod = build(http, modrinth, "AMODAAAA", f"AV00000{1 if same_mods else n}", "A Mod")
        publish(http, f"PACKO00{n}", f"Test Pack 1.{n}", f"2026-0{n}-01T00:00:00Z", [mod],
                {f"overrides/mods/Packs-{n}.jar": f"pack {n}", "overrides/config/a.txt": f"config {n}", **extra})


def as_the_pack_has_it(n: int, same_mods: bool = False) -> dict:
    return {f"AMod-AV00000{1 if same_mods else n}.jar": f"A Mod AV00000{1 if same_mods else n}".encode(),
            f"Packs-{n}.jar": f"pack {n}".encode(), **({"Extra-1.jar": b"extra"} if n == 2 else {})}


CUT_OFF = {  # when the power goes, and whether what's left to do is only noting that it's done
    "before its backup": ("craft_conductor.backup.create", False),
    "at its first start": ("craft_conductor.manager.Manager.start_server", False),
    "at its first start, its backup gone": ("craft_conductor.manager.Manager.start_server", False),
    "once it's in": ("craft_conductor.packupdate._finish", True),
    "between its files": ("craft_conductor.packupdate.copy_member", False),
    "once its files are in": ("craft_conductor.packupdate._finish", True)}


@pytest.mark.parametrize("then", [2, 3], ids=["the same version", "a newer one"])
@pytest.mark.parametrize("at", CUT_OFF)
def test_a_pack_update_that_was_cut_off(make_config, http, modrinth, monkeypatch, at, then):
    """The settings said the new version already: it wasn't offered again, and the one after it left the mods where they
    were and the old version's own files beside its own (#644)."""
    same = "files" in at
    pack_versions(http, modrinth, same)
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    there = backup.list_backups(m.config.backups.dir)
    what, done = CUT_OFF[at]
    real, calls = packupdate.copy_member, []

    def off(*a, **k):
        calls.append(a)
        if at == "between its files" and len(calls) < 3:
            return real(*a, **k)
        raise Off
    with monkeypatch.context() as mp:
        mp.setattr(what, off)
        mp.setattr("craft_conductor.manager.rmtree", lambda *a, **k: None)
        with pytest.raises(Off):
            packupdate.run(SimpleNamespace(m=m, proc=None, want_running=False, last_check=None), "PACKO002")
    if at.endswith("gone"):
        for archive in backup.list_backups(m.config.backups.dir):
            if archive not in there:
                archive.unlink()
    now = fresh(m, http)
    configmod.set_value(now.config.path, "server", "memory", '"5G"')  # (set before it's put right: it stays)
    now.recover()
    assert now.config.modpack.version == ("PACKO002" if done else "PACKO001") and now.recover() is None
    assert ("update the pack again" in (now.recovered or {}).get("message", "")) != done
    assert not (now.config.state_dir / packupdate.UPDATE).exists()
    left = {"Extra-1.jar", "Packs-2.jar"} & mods(now).keys()
    assert bool(left) == (same or done or at.endswith("gone"))
    assert update(now).ok and left <= mods(now).keys()  # (an ordinary update: it takes no file of the pack's own)
    message = packupdate.run(SimpleNamespace(m=now, proc=None, want_running=False, last_check=None), f"PACKO00{then}")
    assert message.startswith(f"Updated the pack to Test Pack 1.{then}") and "kept" not in message, message
    now = fresh(m, http)
    assert mods(now) == {**as_the_pack_has_it(then, same), "Mine.jar": jar("mine")}
    assert (m.server_dir / "config" / "a.txt").read_text() == f"config {then}"
    assert now.config.server.memory == "5G" and now.config.pins["modrinth:AMODAAAA"].version == f"AV00000{1 if same else then}"
    assert packupdate.load_state(m.config.root)["files"].keys() == {"config/a.txt", *(
        f"mods/{x}" for x in as_the_pack_has_it(then) if not x.startswith("AMod"))}
    assert not (m.config.state_dir / ownfiles.NOTE).exists() and ownfiles.own_files(now) == ["mods/Mine.jar"]


# ------------------------------------------------- what's set while an update of the pack isn't put right yet (#644)
def the_daemon(m, proc=None):
    return SimpleNamespace(m=m, proc=proc, want_running=False, last_check=None, stop_server=None, stays_off=lambda proc: False)


@pytest.fixture
def busy_pack(make_config, http, modrinth, monkeypatch):
    """A server made from a pack whose next version changes the server's mods and friends', and ``go(how, since)``: that
    update, with what ``since(m)`` does while it isn't done, or put right."""
    def mod(pid, v, name, players=False):
        x = build(http, modrinth, pid, f"{pid[:4]}000{v}", name)
        return {**x, "env": {"server": "unsupported", "client": "required"}} if players else x
    for n, theirs in ((1, [mod("DROPPEDD", 1, "Dropped"), mod("TWODROPP", 1, "Drop Two"), mod("AFRIENDD", 1, "Friend A", True)]),
                      (2, [mod("NEWXXXXX", 1, "New X"), mod("NEWYYYYY", 1, "New Y"), mod("NEWZZZZZ", 1, "New Z"),
                           mod("BFRIENDD", 1, "Friend B", True), mod("CFRIENDD", 1, "Friend C", True)])):
        publish(http, f"PACKO00{n}", f"Test Pack 1.{n}", f"2026-0{n}-01T00:00:00Z",
                [mod("AMODAAAA", n, "A Mod"), mod("BMODBBBB", n, "B Mod"), *theirs], {"overrides/config/a.txt": str(n)})
    for pid, slug in (("GOODMODD", "goodmod"), ("OTHERMOD", "other"), ("THIRDMOD", "third")):
        modrinth.project(pid, slug, slug.title())
        modrinth.version(pid, "1.0", ["1.21.1"])
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    configmod.append_mod(cfg.path, ModSpec("modrinth", "goodmod"))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    older = backup.create(m.server_dir, m.config.backups.dir, "by-hand", [])

    def go(how, since):
        """What's said of it."""
        def start(self, *a, **k):
            if how != "it fails":
                raise Off
            since(self)
            raise RuntimeError("it doesn't start")
        with monkeypatch.context() as mp:
            mp.setattr(type(m), "start_server", start)
            mp.setattr("craft_conductor.manager.rmtree", lambda *a, **k: None)
            with pytest.raises(Off if how != "it fails" else packupdate.ModpackError) as e:
                packupdate.run(the_daemon(m), "PACKO002")
        if how == "it fails":
            return str(e.value)
        since(m)
        now = fresh(m, http)
        if how == "it was cut off":
            now.recover()
            return now.recovered["message"]
        snapshots.restore_files(older, now)  # (as \"craft-conductor restore\" does)
        return now.forget_interrupted_update()
    return m, go


def settings(m) -> dict:
    return tomllib.loads(configmod.read_text(m.config.path))


HOW_IT_ENDS = pytest.mark.parametrize("how", ["it was cut off", "it fails", "an older backup is put back"])


@HOW_IT_ENDS
def test_what_is_set_while_a_pack_update_isnt_put_right(busy_pack, http, how):
    """Only single values stayed: a mod added or removed since, the server's or friends', was undone without a word."""
    m, go = busy_pack
    path, was = m.config.path, settings(m)

    def since(m):
        configmod.append_mod(path, ModSpec("modrinth", "other"))
        configmod.append_mod(path, ModSpec("modrinth", "dropped"))    # (one the update had taken off, by its short name)
        configmod.remove_mod(path, "modrinth", "goodmod")
        configmod.remove_mod(path, "modrinth", "NEWXXXXX")            # (one it had brought)
        configmod.set_mod_required(path, "modrinth", "NEWYYYYY", False)
        configmod.set_pin(path, "modrinth:AMODAAAA", configmod.Pin("AMOD0009", "1.21.1"))
        m.reload_config()
        sides.set_side(m, "modrinth:BMODBBBB", "players")
        sides.set_side(m, "modrinth:NEWZZZZZ", "players")
        friends = m.config.client.mods
        configmod.set_client_mods(path, ["third", *(x for x in friends if x != "BFRIENDD")], {"third": "beta"})
        configmod.set_value(path, "server", "memory", '"5G"')
        configmod.set_value(path, "updates", "warn_minutes", "[7, 3]")
        configmod.write_text(path, configmod.read_text(path) + "\n# mine\n")
    said = go(how, since).split("\n")
    now = settings(m)
    assert [x["id"] for x in now["mods"]] == ["AMODAAAA", "BMODBBBB", "other", "dropped", "TWODROPP"]
    assert now["client"]["only"] == ["modrinth:BMODBBBB", "modrinth:NEWZZZZZ"] and now["client"]["channels"] == {"third": "beta"}
    assert sorted(now["client"]["mods"]) == ["AFRIENDD", "BMODBBBB", "NEWZZZZZ", "third"]
    assert {k: v["version"] for k, v in now["pins"].items()} == {
        "modrinth:AMODAAAA": "AMOD0009", "modrinth:BMODBBBB": "BMOD0001", "modrinth:TWODROPP": "TWOD0001", "modrinth:AFRIENDD": "AFRI0001"}
    assert (now["server"]["memory"], now["updates"]["warn_minutes"], now["modpack"]) == ("5G", [7, 3], was["modpack"])
    assert configmod.read_text(path).count("# mine") == 1 and not (m.config.state_dir / packupdate.UPDATE).exists()
    assert "you changed this since, but it came with the update and went with it: New Y" in said, said
    # What came with it and was taken off isn't brought again by the next go, nor by the version after it.
    now = fresh(m, http)
    p = packupdate.plan(now, packupdate.open_version(now, "PACKO002"))
    assert [x.name for x in p.kept_removed] == ["New X"] and [x.name for x in p.friends_add] == ["Friend C"]
    assert [x.name for x in p.add] == ["New Y", "New Z"] and [x.name for x in p.kept_held] == ["A Mod"]


@HOW_IT_ENDS
def test_nothing_set_while_a_pack_update_isnt_put_right(busy_pack, how):
    m, go = busy_pack
    was, record = configmod.read_text(m.config.path), packupdate.load_state(m.config.root)
    said = go(how, lambda m: None)
    assert configmod.read_text(m.config.path) == was and packupdate.load_state(m.config.root) == record and "you changed" not in said


def test_a_pack_update_undone_on_other_words_in_the_file(busy_pack, http):
    """A comment of yours, and nothing else: the settings are as before the update, each of them."""
    m, go = busy_pack
    was = settings(m)
    go("it was cut off", lambda m: configmod.write_text(m.config.path, "# mine\n" + configmod.read_text(m.config.path)))
    now = settings(m)
    assert {x["id"]: x for x in now.pop("mods")} == {x["id"]: x for x in was.pop("mods")} and now == was


@pytest.mark.parametrize("since, then, lost", [
    ({}, ("1.21.1", "21.1.100"), []), ({"loader_version": "21.4.60"}, ("1.21.1", "21.1.100"), ["loader_version"]),
    ({"minecraft": "1.21.5"}, ("1.21.5", "21.4.50"), []), ({"minecraft": "1.21.5", "loader_version": "21.5.1"}, ("1.21.5", "21.5.1"), [])])
def test_a_loader_build_chosen_for_the_minecraft_of_the_pack_update(since, then, lost):
    def text(mc, build, pack):
        return (f'[server]\nloader = "neoforge"\nminecraft = "{mc}"\nloader_version = "{build}"\n\n'
                f'[modpack]\nversion = "{pack}"\nname = "{pack}"\n')
    now = text(since.get("minecraft", "1.21.4"), since.get("loader_version", "21.4.50"), "TWO") + "# mine\n"
    out = packupdate._taken_back(text("1.21.1", "21.1.100", "ONE"), text("1.21.4", "21.4.50", "TWO"), now, lambda pid: set())
    assert out == (text(*then, "ONE") + "# mine\n", [], {}, lost)


def test_a_settings_file_that_cant_be_read_after_a_pack_update(busy_pack):
    """Edited by hand while the update tried the server, with a mistake in it: it was written over."""
    m, go = busy_pack
    was = configmod.read_text(m.config.path)
    said = go("it fails", lambda m: configmod.write_text(m.config.path, "[server\nmine"))
    assert "your settings file couldn't be read, so it's as before the update: yours is kept as craft-conductor.toml.old" in said
    assert configmod.read_text(m.config.path) == was and (m.config.root / "craft-conductor.toml.old").read_text() == "[server\nmine"


def test_a_setting_changed_while_the_packs_new_version_is_downloaded(busy_pack, monkeypatch):
    m, go = busy_pack
    fetch = packupdate.Change.fetch
    monkeypatch.setattr(packupdate.Change, "fetch", lambda self, folder: (
        fetch(self, folder), configmod.append_mod(self.path, ModSpec("modrinth", "other")))[0])
    go("it fails", lambda m: None)
    assert settings(m)["mods"][-1]["id"] == "other"


@pytest.mark.parametrize("its_backup", ["there", "gone"])
@pytest.mark.parametrize("same_mods", [False, True], ids=["its mods too", "only its own files"])
def test_your_files_that_a_cut_off_pack_update_had_replaced(make_config, http, modrinth, monkeypatch, same_mods, its_backup):
    """The next go didn't name them any more: the pack's were there already (#649)."""
    pack_versions(http, modrinth, same_mods)
    publish(http, "PACKO002", "Test Pack 1.2", "2026-02-01T00:00:00Z", [build(http, modrinth, "AMODAAAA", f"AV00000{1 if same_mods else 2}", "A Mod")],
            {"overrides/config/a.txt": "config 2", "overrides/config/n.txt": "pack", "overrides/logs/n.txt": "pack", "overrides/zz.txt": "pack"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    yours = [m.server_dir / x for x in ("config/n.txt", "logs/n.txt")]
    for x in yours:
        x.parent.mkdir(exist_ok=True)
        x.write_text("MINE")
    before, copy = backup.list_backups(m.config.backups.dir), packupdate.copy_member

    def off(z, member, *a):
        if member.filename.endswith("zz.txt"):  # (once it has replaced them)
            raise Off
        return copy(z, member, *a)
    with monkeypatch.context() as mp:
        mp.setattr(packupdate, "copy_member", off)
        mp.setattr("craft_conductor.manager.rmtree", lambda *a, **k: None)
        with pytest.raises(Off):
            packupdate.run(the_daemon(m), "PACKO002")
    if its_backup == "gone":
        for x in set(backup.list_backups(m.config.backups.dir)) - set(before):
            x.unlink()
    now = fresh(m, http)
    now.recover()
    said, back = now.recovered["message"].split("\n"), its_backup == "there" and not same_mods
    assert yours[1].read_text() == "MINE" and not list(yours[1].parent.glob("*.old"))  # (no backup has it: from its copy)
    assert yours[0].read_text() == ("MINE" if back else "pack")
    where = "yours are in the backup made just before" if its_backup == "there" else "the backup with yours is gone"
    assert [x for x in said if x.startswith("replaced")] == ([] if back else [f"replaced by the pack's: config/n.txt ({where})"]), said
    message = packupdate.run(the_daemon(now), "PACKO002")
    assert ("config/n.txt (yours" in message) == back and "yours are kept as logs/n.txt.old" in message, message


@pytest.mark.parametrize("there", [True, False], ids=["the server's own there", "none there"])
@pytest.mark.parametrize("ends", ["is cut off", "fails"])
@pytest.mark.parametrize("same_mods", [False, True], ids=["its mods too", "only its own files"])
def test_the_servers_settings_and_lists_after_a_pack_update_that_isnt_done(make_config, http, modrinth, monkeypatch, same_mods, ends, there):
    """The pack has some of its own: the server's stay, and none of the pack's is noted as its own there."""
    lists = ("ops.json", "whitelist.json", "banned-ips.json", "white-list.txt")
    pack_versions(http, modrinth, same_mods)
    publish(http, "PACKO002", "Test Pack 1.2", "2026-02-01T00:00:00Z", [build(http, modrinth, "AMODAAAA", f"AV00000{1 if same_mods else 2}", "A Mod")],
            {"overrides/config/a.txt": "config 2", "overrides/server.properties": "level-name=theirs\nserver-port=25777\nenable-rcon=true\n",
             **{f"overrides/{x}": "theirs" for x in lists}, "overrides/zz.txt": "pack"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    own = {"server.properties": "level-name=ours\nserver-port=25601\nwhite-list=true\n", **{x: "ours" for x in lists}}
    for name in own:
        (m.server_dir / name).write_text(own[name]) if there else (m.server_dir / name).unlink(missing_ok=True)

    def now(names=own) -> dict:
        return {x: (m.server_dir / x).read_text() for x in names if (m.server_dir / x).exists()}

    def the_packs(m) -> set:
        return {*ownfiles._noted(m)[1], *ownfiles.the_packs_left(m), *packupdate.load_state(m.config.root)["files"]} & own.keys()
    copy, trouble = packupdate.copy_member, Off if ends == "is cut off" else OSError("the disk is full")

    def off(z, member, *a):
        if member.filename.endswith("zz.txt"):  # (its last file: the others are in)
            assert not the_packs(m)
            raise trouble
        return copy(z, member, *a)
    with monkeypatch.context() as mp:
        mp.setattr(packupdate, "copy_member", off)
        mp.setattr("craft_conductor.manager.rmtree", lambda *a, **k: None)
        with pytest.raises(Off if ends == "is cut off" else Exception) as e:
            packupdate.run(the_daemon(m), "PACKO002")
    after = fresh(m, http)
    after.recover()
    said = after.recovered["message"] if ends == "is cut off" else str(e.value)
    assert "replaced" not in said and not any(x in said for x in own), said
    # (the settings that came in stayed, see below: that's said, #658)
    assert ("World folder name: the modpack sets theirs." in said.split("\n")) == (not there and same_mods and ends == "is cut off"), said
    assert not the_packs(after) and now(lists) == {x: own[x] for x in lists if there}
    if there or ends == "fails" or not same_mods:  # (put back from its backup. Otherwise the settings that came in are the server's now)
        assert now() == (own if there else {})
    before = now(("server.properties",))
    said = packupdate.run(the_daemon(after), "PACKO002").split("\n")
    assert said.count("kept your changes to server.properties") == (1 if before else 0) == sum("server.properties" in x for x in said), said
    assert now(lists) == {x: own[x] for x in lists if there} and (not before or now(before) == before) and "rcon" not in now()["server.properties"]
    assert not the_packs(after) - ({"server.properties"} if not before else set()) and not (m.config.state_dir / ownfiles.NOTE).exists()


@pytest.mark.parametrize("cut", ["once it's saved", "between the mods' files, its backup gone"])
def test_a_pack_update_of_its_own_files_that_was_cut_off_on_a_running_server(make_config, http, modrinth, monkeypatch, cut):
    """The mods stay the same, but their files are taken out and put again with the server stopped. It was said to have
    finished and to be done again; and a mod's file that was out stayed out."""
    pack_versions(http, modrinth, same_mods=True)
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    there, d = backup.list_backups(m.config.backups.dir), the_daemon(m, m.start_server())
    time.sleep(1.1)  # (the lock file's time is in whole seconds)
    copy2 = shutil.copy2

    def off(*a, **k):
        if "saved" in cut or str(a[1]).startswith(str(m.mods_dir)):
            raise Off
        return copy2(*a, **k)
    with monkeypatch.context() as mp:
        mp.setattr("craft_conductor.manager.rmtree", lambda *a, **k: None)
        mp.setattr("craft_conductor.manager." + ("Manager._journal_end" if "saved" in cut else "shutil.copy2"), off)
        procs, start = [], type(m).start_server
        mp.setattr(type(m), "start_server", lambda self, *a, **k: (procs.append(start(self, *a, **k)), procs[-1])[1])
        with pytest.raises(Off):
            packupdate.run(d, "PACKO002")
    for proc in (*procs, d.proc):
        proc.stop(10)
    if "gone" in cut:
        assert "AMod-AV000001.jar" not in mods(m)
        for x in set(backup.list_backups(m.config.backups.dir)) - set(there):
            x.unlink()
    now = fresh(m, http)
    now.recover()
    said = now.recovered["message"]
    assert ("had finished" in said, "update the pack again" in said) == ("saved" in cut, "gone" in cut), said
    assert now.config.modpack.version == ("PACKO002" if "saved" in cut else "PACKO001") and "AMod-AV000001.jar" in mods(now)


def test_a_mods_update_that_was_cut_off_on_a_modpack_server(make_config, http, modrinth, monkeypatch):
    """What it left goes with the next one, also when the owner deleted one of the pack's own files (#644)."""
    pack_versions(http, modrinth)
    modrinth.project("BBB", "bmod", "B Mod")
    modrinth.version("BBB", "1.0", ["1.21.1"])
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    configmod.append_mod(cfg.path, ModSpec("modrinth", "bmod"))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.mods_dir / "Packs-1.jar").unlink()
    modrinth.version("BBB", "2.0", ["1.21.1"], filename="crash-BBB-2.0.jar")
    with monkeypatch.context() as mp:
        damaged_backups(mp)
        assert not update(m).ok
    now = fresh(m, http)
    now.forget_interrupted_update()
    assert "crash-BBB-2.0.jar" in mods(now)
    modrinth.version("BBB", "3.0", ["1.21.1"])
    assert update(now).ok and sorted(mods(now)) == ["AMod-AV000001.jar", "BBB-3.0.jar"]


def test_a_note_that_doesnt_say_whose_the_files_are(make_config, http, modrinth, monkeypatch):
    """One from a build before this: with a modpack, an ordinary update takes none of them out."""
    pack_versions(http, modrinth)
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.mods_dir / "Extra-1.jar").write_bytes(b"extra")
    (m.config.state_dir / ownfiles.NOTE).write_text(json.dumps({"Extra-1.jar": hashlib.sha1(b"extra").hexdigest()}))
    now = fresh(m, http)
    assert ownfiles.own_files(now) == [] and ownfiles.left_behind(now) == [] and list(ownfiles.the_packs_left(now)) == ["mods/Extra-1.jar"]


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds on to an open file")
def test_an_update_whose_mod_list_is_open_elsewhere_says_so(server, modrinth, monkeypatch):
    from craft_conductor import lock as lockmod
    m, first = server
    modrinth.version("AAA", "3.0", ["1.21.1"])
    real, held = lockmod.save, []

    def save(*a, **k):
        if not held:
            held.append(open(m.config.root / lockmod.LOCK_NAME, "rb"))
            try:
                return real(*a, **k)
            finally:
                held[0].close()
        return real(*a, **k)
    monkeypatch.setattr(lockmod, "save", save)
    monkeypatch.setattr("craft_conductor.private._BUSY_WAITS", ())
    message = update(m).message
    assert message.endswith(f": {lockmod.LOCK_NAME} is open in another program (or Windows won't let Craft Conductor change it): "
                            "close it and try again"), message


# ------------------------------------------------------------------ more ways to lose one (comments on #634)
@pytest.mark.parametrize("ends", ["works", "fails"])
def test_your_own_build_over_a_listed_mods_file(server, modrinth, ends):
    m, first = server
    (m.mods_dir / "AAA-1.0.jar").write_bytes(jar("patched"))
    before = mods(m)
    if ends == "works":
        modrinth.version("AAA", "3.0", ["1.21.1"])
    result = update(m)
    if ends == "works":
        assert result.text.endswith(SAME_NAME + "AAA-1.0 (2).jar")
        assert mods(m) == {"AAA-3.0.jar": b"AAA 3.0", "AAA-1.0 (2).jar.disabled": jar("patched")}
    else:
        assert not result.ok and "kept" not in result.text and mods(m) == before


def test_your_own_file_put_there_while_the_backup_is_unpacked(server, monkeypatch):
    m, first = server
    real = backup.safearchive.ensure_space

    def later(folder, *a):
        if ".restoring" in str(folder):
            (m.mods_dir / "Late.jar").write_bytes(jar("late"))
        return real(folder, *a)
    monkeypatch.setattr(backup.safearchive, "ensure_space", later)
    assert update(m).text.endswith(SINCE + "Late.jar")
    assert mods(m) == {"AAA-1.0.jar": b"AAA 1.0", "Late.jar.disabled": jar("late")}


@pytest.mark.parametrize("build_of_it", ["mine", "mine, for players"])
def test_what_friends_got_while_an_update_that_fails_ran_stays_theirs(server, monkeypatch, build_of_it):
    m, first = server
    theirs = m.config.root / "client-mods" / "Mine.jar"
    (m.mods_dir / "Mine.jar").write_bytes(jar("mine"))
    before, real = mods(m), m.start_server

    def start(*a, **k):
        theirs.parent.mkdir(exist_ok=True)
        theirs.write_bytes(jar(build_of_it))
        return real(*a, **k)
    monkeypatch.setattr(m, "start_server", start)
    result = update(m)
    assert not result.ok and "kept" not in result.text
    assert theirs.read_bytes() == jar(build_of_it) and mods(m) == before


def test_a_new_version_whose_file_differs_in_capitals_only(make_config, http, modrinth, monkeypatch):
    """On Windows the update's Good.jar was there by the listed good.jar's name too, and was taken for the owner's."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"], filename="good.jar", content=jar("1.0"))
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    assert update(m).ok
    modrinth.version("AAA", "2.0", ["1.21.1"], filename="Good.jar", content=jar("2.0"))

    def start(*a, **k):
        assert "Good.jar" in mods(m)
        raise UpgradeError("it doesn't start")
    monkeypatch.setattr(m, "start_server", start)
    result = update(m)
    assert "it doesn't start" in result.message and "kept" not in result.text and mods(m) == {"good.jar": jar("1.0")}


@pytest.mark.parametrize("changes", ["a config", "your file's name", "the pack's mod", "a mod that crashes"])
def test_a_pack_update_of_only_its_own_files_while_the_server_runs(make_config, http, modrinth, monkeypatch, changes):
    """Windows doesn't let go of a mod file the server uses: it's stopped first when one has to go, and only then."""
    one = build(http, modrinth, "AMODAAAA", "AV000001", "A Mod")
    publish(http, "PACKO001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [one], {"overrides/mods/Packs-1.jar": "pack 1"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKO001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.mods_dir / "Packs-2.jar").write_bytes(jar("mine"))
    before = mods(m)
    publish(http, "PACKO002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [one], {
        "a config": {"overrides/mods/Packs-1.jar": "pack 1", "overrides/config/a.txt": "2"},
        "your file's name": {"overrides/mods/Packs-1.jar": "pack 1", "overrides/mods/Packs-2.jar": "pack 2"},
        "the pack's mod": {"overrides/mods/Packs-1.jar": "pack 1.1"},
        "a mod that crashes": {"overrides/mods/Packs-1.jar": "pack 1", "overrides/mods/Packs-2.jar": "pack 2",
                               "overrides/mods/crash.jar": "x"}}[changes])
    first = m.start_server()
    d = SimpleNamespace(m=m, proc=first, want_running=True, last_check=None, stays_off=lambda proc: False)
    real, up = packupdate.Change.write, []

    def write(self):
        up.append(first.running)
        real(self)
    monkeypatch.setattr(packupdate.Change, "write", write)
    try:
        if changes == "a mod that crashes":
            with pytest.raises(Exception, match="rolled back"):
                packupdate.run(d, "PACKO002")
            assert mods(m) == before and not m.lock.failed_plans and m.check()[0].plan  # (its mods are fine: not held back)
        else:
            message = packupdate.run(d, "PACKO002")
            assert (SAME_NAME + "Packs-2 (2).jar" in message) is (changes == "your file's name"), message
        assert up == [changes == "a config"] and d.proc.running and (d.proc is first) is (changes == "a config")
    finally:
        for proc in (first, d.proc):
            proc.stop(10)


def test_a_start_that_updates_first_names_what_it_kept(hub_env, modrinth):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "goodmod"})[0] == 200
    try:
        d.start_server()
        d.stop_server()
        modrinth.version("AAA", "9.0", ["1.21.1"])
        (d.m.mods_dir / "AAA-9.0.jar").write_bytes(jar("mine"))
        assert d.start_server() == "updated and started" + SAME_NAME + "AAA-9.0 (2).jar"
        d.stop_server()
        modrinth.version("AAA", "9.1", ["1.21.1"])
        assert d.start_server() == "updated and started"
    finally:
        d.want_running = False
        d.stop_server()


# ------------------------------------------------------------------ one that's on and one that's off, of the same name (#641)
@pytest.mark.parametrize("system", ["here", "Linux"])
def test_switching_one_never_writes_over_the_other(hub_env, monkeypatch, system):
    hub, c = hub_env
    login(c)
    m = hub.get("alpha").m
    m.mods_dir.mkdir(parents=True, exist_ok=True)
    on, off = m.mods_dir / "Mine.jar", m.mods_dir / "Mine.jar.disabled"

    def ask(action, **more):
        code, answer, _ = c.post("/api/servers/alpha/mods/jar", {"name": "Mine.jar", "action": action, **more})
        return code, answer.get("error"), {p.name: p.read_bytes() for p in m.mods_dir.glob("Mine*")}
    if system == "Linux":  # (a rename writes over what's there)
        monkeypatch.setattr(Path, "rename", lambda self, to: os.replace(self, to))
    on.write_bytes(b"new")
    off.write_bytes(b"old")
    both = {on.name: b"new", off.name: b"old"}
    why = "Mine.jar is in the mods folder twice, on and switched off: remove or rename one of the two first"
    assert ask("disable") == ask("enable") == ask("enable", off=True) == (400, why, both)
    assert ask("remove", off=True) == (200, None, {on.name: b"new"})  # (the row that's off: it took the other one)
    assert ask("disable", off=False) == (200, None, {off.name: b"new"})
    on.write_bytes(b"newer")
    assert ask("remove", off=False) == (200, None, {off.name: b"new"})
    assert ask("remove", off=False) == (200, None, {})


def test_the_one_thats_off_beside_an_updates_file(server):
    """(An own file switched off, and then an update brings one of that name.)"""
    m, _ = server
    off = m.mods_dir / "AAA-1.0.jar.disabled"
    off.write_bytes(b"mine")
    with pytest.raises(UpgradeError, match="twice"):
        m.set_jar("AAA-1.0.jar", "enable", True)
    m.set_jar("AAA-1.0.jar", "remove", True)
    assert not off.exists() and (m.mods_dir / "AAA-1.0.jar").exists()


def test_the_crash_help_never_writes_over_a_file_friends_have(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    theirs = clientpack.client_dir(d.m.config) / "Mine.jar"
    for path, text in ((d.m.mods_dir / "Mine.jar", b"the server's"), (theirs, b"friends'")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text)
    d.problem = {"actions": [{"kind": "jar-to-players", "filename": "Mine.jar", "name": "Mine"}]}
    code, answer, _ = c.post("/api/servers/alpha/problem/fix", {"kind": "jar-to-players", "filename": "Mine.jar"})
    assert code == 409 and answer["error"] == "friends' download already has Mine.jar"
    assert theirs.read_bytes() == b"friends'" and (d.m.mods_dir / "Mine.jar").read_bytes() == b"the server's"


# ------------------------------------------------------------------ a file chosen under Local files (#646)
@pytest.fixture
def uploads(hub_env, modrinth):
    """A server with goodmod's AAA-9.0.jar installed, and what adding a file of this computer to it answers."""
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    modrinth.version("AAA", "9.0", ["1.21.1"], content=jar("9.0"))
    assert c.post("/api/servers/alpha/mods/add", {"source": "modrinth", "id": "goodmod"})[0] == 200
    d.start_server()
    d.stop_server()
    hub.http.posts["https://api.modrinth.com/v2/version_files"] = lambda b: {
        x: {"project_id": "AAA"} for x in b["hashes"] if x == hashlib.sha1(jar("9.0")).hexdigest()}

    def add(name, data):
        code, answer, _ = c.call("POST", f"/api/servers/alpha/mods/local?filename={name}", raw=data)
        assert not list(d.m.mods_dir.glob(".upload*"))
        return code, answer.get("error") or {k: answer[k] for k in ("managed", "already") if k in answer}
    yield d, add
    d.want_running = False
    d.stop_server()


def test_the_file_of_a_listed_mod_chosen_again(uploads):
    """It was put over the installed one, and then deleted: the server started without the mod."""
    d, add = uploads
    installed = d.m.mods_dir / "AAA-9.0.jar"
    already = (200, {"managed": True, "already": True})
    assert add("AAA-9.0.jar", jar("9.0")) == already and mods(d.m) == {"AAA-9.0.jar": jar("9.0")}
    assert add("Renamed.jar", jar("9.0")) == (200, {"managed": True}) and mods(d.m) == {"AAA-9.0.jar": jar("9.0")}
    taken = "a mod on the list, or the modpack, has a file named {}: rename yours first"
    for name in ("AAA-9.0.jar", "aaa-9.0.jar"):
        assert add(name, jar("another")) == (409, taken.format(name)) and mods(d.m) == {"AAA-9.0.jar": jar("9.0")}
    installed.unlink()
    assert add("AAA-9.0.jar", jar("another"))[0] == 409 and add("aaa-9.0.jar", jar("9.0")) == already  # (put back)
    d.start_server()
    assert mods(d.m) == {"AAA-9.0.jar": jar("9.0")}


@pytest.mark.parametrize("site", ["knows it", "doesn't know the file", "can't be reached"])
@pytest.mark.parametrize("auto", [True, False], ids=["auto-on", "auto-off"])
def test_the_file_of_a_mod_that_was_just_removed(uploads, http, monkeypatch, site, auto):
    """It's in the mods folder until the next start, and that one took the file that was chosen out (#646)."""
    d, add = uploads
    configmod.set_value(d.m.config.path, "updates", "auto_upgrade", "true" if auto else "false")
    configmod.remove_mod(d.m.config.path, "modrinth", "goodmod")
    d.m.reload_config()
    if site != "knows it":
        http.posts.pop("https://api.modrinth.com/v2/version_files")
    if site == "can't be reached":
        monkeypatch.setattr(http, "get_json", lambda *a, **kw: (_ for _ in ()).throw(HttpError("https://api.modrinth.com", None, "no internet")))
    assert add("aaa-9.0.jar" if os.name == "nt" else "AAA-9.0.jar", jar("9.0")) == (200, {"managed": site != "can't be reached"})
    assert [s.id for s in d.m.config.mods] == ([] if site == "can't be reached" else ["goodmod"])
    for _ in range(2):
        d.start_server()
        assert mods(d.m) == {"AAA-9.0.jar": jar("9.0")}
        d.stop_server()


@pytest.mark.parametrize("removed", [False, True], ids=["moved", "moved and removed"])
@pytest.mark.parametrize("auto", [True, False], ids=["auto-on", "auto-off"])
def test_the_file_of_a_mod_that_was_just_moved_to_players(uploads, auto, removed):
    """"Already on this server", the page said, and the next start took it off (#646)."""
    d, add = uploads
    configmod.set_value(d.m.config.path, "updates", "auto_upgrade", "true" if auto else "false")
    sides.set_side(d.m, "modrinth:AAA", "players")
    if removed:
        configmod.remove_mod(d.m.config.path, "modrinth", "goodmod")
        d.m.reload_config()
    assert add("AAA-9.0.jar", jar("another"))[0] == 409 and d.m.config.client.only == ["modrinth:AAA"]
    assert add("AAA-9.0.jar", jar("9.0")) == (200, {"managed": True})
    assert d.m.config.client.only == [] and [s.id for s in d.m.config.mods] == ["goodmod"]
    for _ in range(2):
        d.start_server()
        assert mods(d.m) == {"AAA-9.0.jar": jar("9.0")}
        d.stop_server()


@pytest.mark.parametrize("how", ["removed", "moved to Players"])
def test_the_file_of_a_mod_from_curseforge_isnt_said_to_be_on_modrinth(uploads, http, how):
    from test_sides import serve_curseforge
    d, add = uploads
    serve_curseforge(http, {"cfmap": (4242, "Cf Map")})
    configmod.set_value(d.m.config.path, "curseforge", "api_key", '"k"')
    configmod.append_mod(d.m.config.path, ModSpec("curseforge", "4242"))
    d.m.reload_config()
    d.check_for_updates(allow_stopped=True)
    assert "cfmap.jar" in mods(d.m)
    if how == "removed":
        configmod.remove_mod(d.m.config.path, "curseforge", "4242")
        d.m.reload_config()
    else:
        sides.set_side(d.m, "curseforge:4242", "players")
    assert add("cfmap.jar", b"cfmap jar") == (200, {"managed": True, "already": True})
    for auto in ("false", "true"):
        configmod.set_value(d.m.config.path, "updates", "auto_upgrade", auto)
        d.m.reload_config()
        d.start_server()
        assert "cfmap.jar" in mods(d.m)
        d.stop_server()


def test_another_build_by_the_name_of_a_mod_that_was_just_removed(uploads):
    d, add = uploads
    configmod.remove_mod(d.m.config.path, "modrinth", "goodmod")
    d.m.reload_config()
    assert add("AAA-9.0.jar", jar("my own")) == (200, {"managed": False}) and d.m.lock.mods == []
    d.start_server()
    assert mods(d.m) == {"AAA-9.0.jar": jar("my own")}


def test_a_file_by_the_name_of_the_packs(uploads):
    d, add = uploads
    packs = d.m.mods_dir / "Packs.jar"
    packs.write_bytes(jar("pack"))
    packupdate.record(d.m.config.root, "modrinth", "PACK0000", "PACKO001", "Test Pack", {}, [], {},
                      {"mods/Packs.jar": hashlib.sha1(jar("pack")).hexdigest()}, {})
    assert add("Packs.jar", jar("another"))[0] == 409 and add("Packs.jar", jar("pack")) == (200, {"managed": True, "already": True})
    assert packs.read_bytes() == jar("pack")


def test_a_newer_build_of_your_own_file(uploads, monkeypatch):
    d, add = uploads
    mine, own = d.m.mods_dir / "Mine.jar", (200, {"managed": False})
    assert add("Mine.jar", jar("old")) == own and mine.read_bytes() == jar("old")
    with monkeypatch.context() as mp:  # (the connection is lost halfway)
        from craft_conductor import hub as hubmod
        real = hubmod.receive

        def receive(handler, dest, most):
            handler.rfile = io.BytesIO(handler.rfile.read(int(handler.headers["Content-Length"]))[:20])
            return real(handler, dest, most)
        mp.setattr(hubmod, "receive", receive)
        assert add("Mine.jar", jar("new")) == (400, "the upload was interrupted") and mine.read_bytes() == jar("old")
    assert add("Mine.jar", jar("new")) == own and mine.read_bytes() == jar("new")
    d.m.set_jar("Mine.jar", "disable")
    before = mods(d.m)
    assert add("Mine.jar", jar("newer")) == (409, "Mine.jar is in the mods folder already, switched off: remove or rename that one first")
    assert mods(d.m) == before


def test_a_file_of_a_mod_with_only_early_builds_isnt_thrown_away(uploads, monkeypatch):
    """"Already on the list", the page said, and the mod was nowhere."""
    d, add = uploads
    from craft_conductor import web

    def refuse(self, q, b):
        raise web.ApiError(409, "Good Mod only has beta builds for Minecraft 1.21.1", confirm="early:beta")
    monkeypatch.setattr(web.Api, "add_mod", refuse)
    d.m.lock.mods.clear()
    (d.m.mods_dir / "AAA-9.0.jar").unlink()
    assert add("AAA-9.0.jar", jar("9.0")) == (200, {"managed": False}) and mods(d.m) == {"AAA-9.0.jar": jar("9.0")}


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds on to a file that's open")
@pytest.mark.parametrize("running", [True, False], ids=["the server runs", "another program"])
def test_a_mod_file_that_is_in_use(hub_env, monkeypatch, running):
    """Windows' own error was shown, with the whole path; and a move left the file on both sides (#647)."""
    hub, c = hub_env
    login(c)
    d, url = hub.get("alpha"), "/api/servers/alpha/"
    theirs = clientpack.client_dir(d.m.config)
    for path in (d.m.mods_dir / "Mine.jar", d.m.mods_dir / "Off.jar.disabled", theirs / "Friends.jar"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(jar("mine"))
    monkeypatch.setattr(d, "proc", SimpleNamespace(running=running))
    problem = {"actions": [{"kind": k, "filename": "Mine.jar", "name": "Mine"} for k in ("jar-to-players", "disable-jar")]}

    def everything():
        return {p.name: p.read_bytes() for folder in (d.m.mods_dir, theirs) for p in folder.iterdir()}
    before = everything()

    def fix(kind):
        d.problem = problem
        return c.post(url + "problem/fix", {"kind": kind, "filename": "Mine.jar"})
    tries = {"Mine.jar": [
        lambda: c.post(url + "mods/jar", {"name": "Mine.jar", "action": "disable"}),
        lambda: c.post(url + "mods/jar", {"name": "Mine.jar", "action": "remove"}),
        lambda: c.post(url + "mods/jar/to-players", {"name": "Mine.jar"}),
        lambda: fix("jar-to-players"), lambda: fix("disable-jar"),
        lambda: c.call("POST", url + "mods/local?filename=Mine.jar", raw=jar("newer"))],
        "Off.jar": [lambda: c.post(url + "mods/jar", {"name": "Off.jar", "action": "enable", "off": True})],
        "Friends.jar": [
            lambda: c.post(url + "client/local/remove", {"name": "Friends.jar"}),
            lambda: c.post(url + "client/local/to-server", {"name": "Friends.jar"}),
            lambda: c.call("POST", url + "client/local?filename=Friends.jar", raw=jar("newer"))]}
    with open(d.m.mods_dir / "Mine.jar", "rb"), open(d.m.mods_dir / "Off.jar.disabled", "rb"), open(theirs / "Friends.jar", "rb"):
        for name, asked in tries.items():
            why = (f"the server is using {name}: stop the server first" if running and name != "Friends.jar" else
                   f"{name} is open in another program (or Windows won't let Craft Conductor change it): close it and try again")
            for n, ask in enumerate(asked):
                code, answer, _ = ask()
                assert (code, answer.get("error"), everything()) == (409, why, before), (name, n)
    monkeypatch.setattr(d, "proc", None)
    assert all(ask()[0] == 200 for ask in (tries["Mine.jar"][3], tries["Off.jar"][0], tries["Friends.jar"][1]))  # (let go: it works)
    assert everything() == {"Mine.jar": jar("mine"), "Off.jar": jar("mine"), "Friends.jar": jar("mine")}


# ------------------------------------------------- a world put in the server's folder while an update is tried (#689)
STAYS = "\nAdded since the update began, so kept in the server's folder: "
CASTLE = {"Our Castle/level.dat": b"by hand", "Our Castle/region/r.7.7.mca": b"built for a year"}


def put(server_dir: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        (server_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (server_dir / rel).write_bytes(data)


def files_of(server_dir: Path) -> dict[str, bytes]:
    return {p.relative_to(server_dir).as_posix(): p.read_bytes() for p in server_dir.rglob("*") if p.is_file() and "logs" not in p.parts}


def while_it_starts(m, act) -> None:
    """``act()`` as an update's start goes on, which has made the server's own worlds by then. The start fails."""
    start = m.start_server

    def meanwhile(lock=None):
        if lock is not None:
            put(m.server_dir, {f"world{side}/{x}": b"by the start" for side in ("", "_nether", "_the_end") for x in ("level.dat", "level.dat_old")})
            act()
        return start(lock)
    m.start_server = meanwhile


def nothing_beside(m) -> bool:
    return not [p.name for p in m.server_dir.parent.iterdir() if p.name.startswith(m.server_dir.name + ".")]


@pytest.mark.parametrize("what, stays", [
    (CASTLE, "Our Castle"), ({"Castle/Castle/level.dat": b"x"}, "Castle"), ({"saves/Castle/level.dat": b"x", "saves/b.txt": b"x"}, "saves"),
    ({".minecraft/saves/Castle/level.dat": b"x"}, ".minecraft"), ({"Castle/level.dat_old": b"x"}, "Castle"),
    ({"Castle.zip": b"x", "B.ZIP": b"x", **CASTLE}, "B.ZIP, Castle.zip, Our Castle"),
    ({}, ""), ({"notes.txt": b"x", "new-mods-folder/data/a.zip": b"x", "a/b/c/d/level.dat": b"x", "plugins/a/level.dat": b"x"}, "")],
    ids=["a world", "a folder in a folder", "among saves", "a game's whole folder", "only level.dat_old", "zips and a world", "nothing", "anything else"])
def test_a_world_put_there_while_an_update_starts_stays(server, what, stays):
    m, _ = server
    before = files_of(m.server_dir)
    while_it_starts(m, lambda: put(m.server_dir, what))
    result = update(m)
    assert not result.ok and nothing_beside(m) and not m.journal_path.exists()
    assert files_of(m.server_dir) == {**before, **(what if stays else {})}
    assert result.text.endswith(STAYS + stays) if stays else "Added since" not in result.text, result.text


def test_its_moved_not_copied_and_a_mod_file_is_said_too(server):
    m, _ = server
    there = {}

    def act():
        put(m.server_dir, {**CASTLE, "mods/Late.jar": jar("late")})
        there.update({rel: os.stat(m.server_dir / rel).st_ino for rel in CASTLE})
    while_it_starts(m, act)
    text = update(m).text
    assert {rel: os.stat(m.server_dir / rel).st_ino for rel in CASTLE} == there
    assert text.endswith(SINCE + "Late.jar" + STAYS + "Our Castle"), text


def test_the_servers_own_world_by_another_name_isnt_kept(server):
    m, _ = server
    put(m.server_dir, {"server.properties": b"level-name=Home\n"})
    before = files_of(m.server_dir)
    while_it_starts(m, lambda: put(m.server_dir, {f"Home{x}/level.dat": b"by the start" for x in ("", "_nether", "_the_end")}))
    text = update(m).text
    assert text.endswith(STAYS + "world, world_nether, world_the_end"), text  # (this server's start doesn't make those)
    assert {k: v for k, v in files_of(m.server_dir).items() if not k.startswith("world")} == before


def test_what_a_modpacks_new_version_brought_goes_with_it(make_config, http, modrinth):
    good, crash = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "CRASHMOD", "CRASHV01", "crash")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good], {})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http)
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    before = files_of(m.server_dir)
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [good, crash],
            {"overrides/extras.zip": "the pack's", "overrides/saves/Lobby/level.dat": "the pack's", "server-overrides/saves/LOBBY/level.dat": "its last"})
    came = []
    while_it_starts(m, lambda: (came.extend(sorted(files_of(m.server_dir))), put(m.server_dir, CASTLE)))
    with pytest.raises(modpack.ModpackError, match="rolled back") as e:
        packupdate.run(daemon_of(m), "PACKV002")
    assert {"extras.zip", "saves/Lobby/level.dat"} <= set(came)
    assert files_of(m.server_dir) == {**before, **CASTLE} and (STAYS + "Our Castle") in str(e.value), str(e.value)


@pytest.fixture
def new_files(make_config, http, modrinth):
    """``go(same_mods)``: a server made from a modpack whose next version brings a world, a .zip and other settings, and those files."""
    def go(same_mods):
        for n, files in ((1, {"config/a.txt": "one"}), (2, new := {"config/a.txt": "two", "extras.zip": "the pack's", "Lobby/level.dat": "the pack's",
                                                                   "Lobby/region/r.0.0.mca": "the pack's"})):
            good = build(http, modrinth, "GOODMODA", f"GOODV00{1 if same_mods else n}", "Good Mod")
            publish(http, f"PACKV00{n}", f"Test Pack 1.{n}", f"2026-0{n}-01T00:00:00Z", [good], {f"overrides/{k}": v for k, v in files.items()})
        cfg = make_config()
        modpack.apply(cfg.root, "PACKV001", http)
        m = manager(configmod.load(cfg.root), http, ["1.21.1"])
        assert update(m).ok
        return m, {k: v.encode() for k, v in new.items()}
    return go


@pytest.mark.parametrize("same_mods", [False, True], ids=["other mods too", "only its own files"])
@pytest.mark.parametrize("ends", ["a full disk", "by force"])
@pytest.mark.parametrize("name", ["Lobby/level.dat", "Lobby/region/r.0.0.mca", "extras.zip", "config/a.txt"])
def test_a_modpacks_file_thats_half_there_is_nobodys(new_files, http, monkeypatch, name, ends, same_mods):
    """A half level.dat, or .zip, wasn't the pack's by its checksum, so it was kept as the person's when the update was put
    back; the next update left that broken world as it was."""
    m, new = new_files(same_mods)
    before, real, left = files_of(m.server_dir), packupdate.copy_member, []

    def half(z, member, folder, parts):
        done = real(z, member, folder, parts)
        if "/".join(parts) == name:
            folder.joinpath(*parts).write_bytes(b"th")
            left.extend(k for k, v in files_of(m.server_dir).items() if v == b"th")
            raise OSError(28, "No space left on device") if "disk" in ends else Off
        return done
    with monkeypatch.context() as mp:
        mp.setattr(packupdate, "copy_member", half)
        if ends == "by force":
            mp.setattr(packupdate, "rmtree", lambda *a, **k: None)
        with pytest.raises(Off if ends == "by force" else (OSError, modpack.ModpackError)) as e:
            packupdate.run(daemon_of(m), "PACKV002")
    assert not left and "Added since" not in str(e.value) and nothing_beside(m) is (ends != "by force")
    now = fresh(m, http)
    now.recover()
    assert "Added since" not in (now.recovered or {}).get("message", "") and nothing_beside(m)
    there = files_of(m.server_dir)
    if same_mods and ends == "by force":   # (what's in stays, and the next update goes on)
        assert there.keys() - before.keys() <= new.keys() and all(v == new.get(k, v) or v == before.get(k) for k, v in there.items())
    else:
        assert there == before
    message = packupdate.run(daemon_of(now), "PACKV002")
    assert "the world stays" not in message and "kept" not in message, message
    assert {k: v for k, v in files_of(m.server_dir).items() if "mods/" not in k} == {**{k: v for k, v in before.items() if "mods/" not in k}, **new} and nothing_beside(m)


def test_a_modpacks_file_that_cant_be_moved_to_its_place_is_written_there(new_files, monkeypatch):
    """...as before: the running server has the one that's there open, say."""
    m, new = new_files(True)
    move = packupdate.private.replace

    def in_use(src, dst):
        if Path(dst) == m.server_dir / "config" / "a.txt":
            raise PermissionError(13, "The process cannot access the file", str(dst))
        return move(src, dst)
    monkeypatch.setattr(packupdate.private, "replace", in_use)
    packupdate.run(daemon_of(m), "PACKV002")
    assert new.items() <= files_of(m.server_dir).items() and nothing_beside(m)


@pytest.mark.parametrize("after", [False, True], ids=["before the step", "after the step"])
def test_its_never_lost_wherever_putting_back_is_cut_off(server, http, monkeypatch, after):
    """The power goes at each step of putting the backup back, one after the other. The next start finds the world, and says so."""
    m, _ = server
    before, steps, two = files_of(m.server_dir), [], {**CASTLE, "Castle.zip": b"mine"}
    for n in itertools.count():
        m, count, ended = fresh(m, http), itertools.count(), []
        m.lock.failed_plans.clear()  # (the same update once more)
        while_it_starts(m, lambda: put(m.server_dir, two))

        def step(name, real):
            def one(*a, **k):
                if ended:
                    raise Off
                if (here := next(count)) == n and not after:
                    ended.append(name)
                    raise Off
                out = real(*a, **k)
                if here == n:
                    ended.append(name)
                    raise Off
                return out
            return one
        with monkeypatch.context() as mp:
            for name in ("_note_kept", "_drop_staging", "rmtree"):
                mp.setattr(backup, name, step(name, getattr(backup, name)))
            mp.setattr(backup.removal, "rename", step("rename", backup.removal.rename))
            try:
                assert not update(m).ok
            except Off:
                steps += ended
        if not ended:
            break
        now = fresh(m, http)
        now.recover()
        found = files_of(now.server_dir)
        assert found == {**before, **two} and nothing_beside(now), (n, ended, sorted(found))
        assert STAYS + "Castle.zip, Our Castle" in now.recovered["message"], (n, ended, now.recovered)
        for name in ("Our Castle", "Castle.zip"):
            shutil.rmtree(now.server_dir / name) if name == "Our Castle" else (now.server_dir / name).unlink()
        shutil.rmtree(now.server_dir / "world", ignore_errors=True)
    assert steps == ["_note_kept", "_note_kept", "rename", "rename", "rename", "rename", "rmtree", "rmtree"]


def test_one_that_cant_be_moved_stays_where_it_is(server, http, monkeypatch):
    """Nothing is put back then, and nothing is deleted. It goes on once it can be."""
    m, _ = server
    before, two, real = files_of(m.server_dir), {**CASTLE, "Castle.zip": b"mine"}, backup.removal.rename
    while_it_starts(m, lambda: put(m.server_dir, two))

    def in_use(src, dst, wait=60.0):
        if Path(src).name == "Our Castle":
            raise PermissionError(13, "The process cannot access the file", str(src))
        return real(src, dst, wait)
    with monkeypatch.context() as mp:
        mp.setattr(backup.removal, "rename", in_use)
        text = update(m).text
    assert "Our Castle in the server's folder is open in another program" in text and "putting the backup" in text.lower(), text
    assert two.items() <= files_of(m.server_dir).items() and nothing_beside(m) and m.journal_path.exists()
    now = fresh(m, http)
    now.recover()
    message = now.recovered["message"]
    assert files_of(now.server_dir) == {**before, **two} and message.endswith(STAYS + "Castle.zip, Our Castle"), message
    assert "The world had changed since: as it was, it's in the backup" in message


def test_one_thats_in_use_for_a_while(server, monkeypatch):
    """Another program (what copies it there, an antivirus) lets go of it after half a minute: it's waited for."""
    m, _ = server
    before, real, clock = files_of(m.server_dir), Path.rename, [0.0]
    while_it_starts(m, lambda: put(m.server_dir, CASTLE))

    def rename(self, target):
        if self.name == "Our Castle" and clock[0] < 30:
            raise PermissionError(13, "The process cannot access the file", str(self))
        return real(self, target)
    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(backup.removal, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s)))
    text = update(m).text
    assert "rolled back" in text and text.endswith(STAYS + "Our Castle"), text
    assert files_of(m.server_dir) == {**before, **CASTLE} and nothing_beside(m) and 30 <= clock[0] < 31


def test_the_unpacked_copy_isnt_deleted_while_something_is_in_it(server, monkeypatch):
    m, first = server
    staging = m.server_dir.with_name(m.server_dir.name + ".restoring")
    put(staging / "server", CASTLE)
    backup._note_kept(staging, ["Our Castle"])
    with monkeypatch.context() as mp:
        mp.setattr(backup.removal, "rename", lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, "in use")))
        with pytest.raises(backup.RestoreError, match="couldn't be put back: they're in .*restoring. If another program"):
            backup.restore(first, m.server_dir)
    assert files_of(staging / "server") == CASTLE
    backup.restore(first, m.server_dir)   # (one that's picked by hand: what isn't in it goes, as before)
    assert nothing_beside(m) and not (m.server_dir / "Our Castle").exists()
