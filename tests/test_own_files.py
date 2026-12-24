"""Which mod files are the owner's own (ownfiles.py): never one that an update or an install put there, also when it was cut
off or couldn't be undone (#595). A roll back kept such a file, switched off, and named it as the owner's."""

import io
import shutil
import zipfile
from types import SimpleNamespace

import pytest

from craft_conductor import backup, config as configmod, modpack, ownfiles, packupdate, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon

from test_manager import manager, update
from test_pack_update import build, publish


def jar(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("what.txt", text)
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
