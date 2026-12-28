"""A restore that was cut off by force had moved the server's own world (a backup without it leaves it as it is) into
``<server>.restoring``: it's never deleted there, and the server never starts without it (#691)."""

import time
from pathlib import Path

import pytest

from craft_conductor import backup, config as configmod, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon
from craft_conductor.manager import UpgradeError

from test_manager import manager, update

REAL = {"world/level.dat": b"played for a year", "world/region/r.0.0.mca": b"a castle"}
NEW = {"world/level.dat": b"a world Minecraft just made"}
STILL_THERE = "files of the server's that a restore had moved couldn't be put back: they're in "
LOOK = "files of the server's that a restore had moved may still be in "


class Off(BaseException):
    """The power goes."""


def put(folder: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_bytes(data)


def world(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in (folder / "world").rglob("*") if p.is_file()}


def fresh(m, http):
    return manager(configmod.load(m.config.root), http, ["1.21.1"])


@pytest.fixture
def server(make_config, http, modrinth):
    """A server with a world, and a backup of all but its world."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "goodmod")])
    m = manager(cfg, http, ["1.21.1"])
    assert update(m).ok
    put(m.server_dir, REAL)
    without = backup.create(m.server_dir, cfg.backups.dir, "without", [], ["mods", "configs", "players", "maps"])
    snapshots.record(without, m, ["mods", "configs", "players", "maps"])
    return m, without


def beside(m, name: str = "") -> list[Path]:
    return sorted(m.server_dir.parent.glob(f"{m.server_dir.name}.{name}*"))


def cut_off(m, archive, monkeypatch) -> Path:
    """The power goes right before the folders are swapped: the world is in the folder that's returned, and nowhere else."""
    real = backup.removal.rename

    def rename(src, dst, wait=60.0):
        if Path(src) == m.server_dir:
            raise Off
        real(src, dst, wait)
    with monkeypatch.context() as mp:
        mp.setattr(backup.removal, "rename", rename)
        mp.setattr(backup, "_drop_staging", lambda *a: None)
        with pytest.raises(Off):
            backup.restore(archive, m.server_dir)
    staging, = beside(m)
    assert staging.name == "server.restoring" and world(staging / "server") == REAL and not (m.server_dir / "world").exists()
    return staging


def in_use(monkeypatch, name: str = "world"):
    """Another program has a file open in the folder ``name`` (Windows): it can't be moved."""
    real = Path.rename

    def rename(self, target):
        if self.name == name:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process", str(self))
        return real(self, target)
    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(backup.os, "replace", lambda a, b, real=backup.os.replace: rename(Path(a), b) if Path(a).name == name else real(a, b))
    monkeypatch.setattr(time, "sleep", lambda s, real=time.sleep: real(min(s, 0.01)))
    now = time.monotonic
    monkeypatch.setattr(backup.removal.time, "monotonic", lambda: now() * 1000)  # (its wait, a thousand times faster)


def test_an_ordinary_one_is_as_it_was(server, http, monkeypatch):
    m, without = server
    backup.restore(without, m.server_dir)
    assert world(m.server_dir) == REAL and not beside(m) and fresh(m, http).recover() is None
    cut_off(m, without, monkeypatch)
    now = fresh(m, http)
    assert now.recover() == backup.PUT_BACK and world(m.server_dir) == REAL
    assert snapshots.roll_back(without, now).splitlines()[1:] == ["The world isn't in this backup: it stays as it is."]  # (#704)
    assert world(m.server_dir) == REAL and not beside(m)


def test_the_server_doesnt_start_without_its_world(server, http, monkeypatch):
    """Another program has the world open at the first start: that start is refused, and says why. The next one goes on by itself."""
    m, without = server
    staging = cut_off(m, without, monkeypatch)
    now = fresh(m, http)
    d, started = Daemon(now, autostart=False), []
    monkeypatch.setattr(now, "start_server", lambda *a, **k: started.append(1))
    with monkeypatch.context() as mp:
        in_use(mp)
        for go in (d.start_server, now.recover, lambda: backup.restore(without, m.server_dir), lambda: snapshots.roll_back(without, now)):
            with pytest.raises((UpgradeError, backup.RestoreError)) as e:
                go()
            assert str(e.value) == f"{STILL_THERE}{staging}. If another program has one of them open, close it, then try again"
            assert world(staging / "server") == REAL and not (m.server_dir / "world").exists() and not started
    assert now.recover() == backup.PUT_BACK
    assert world(m.server_dir) == REAL
    backup.restore(without, m.server_dir)
    assert world(m.server_dir) == REAL and not beside(m)


@pytest.mark.parametrize("then", ["starts", "a restore"])
def test_with_another_world_in_its_place(server, http, monkeypatch, then):
    """An older version started the server without it, and Minecraft made a new world: both stay, and it's said where the old one is."""
    m, without = server
    cut_off(m, without, monkeypatch)
    put(m.server_dir, NEW)
    now = fresh(m, http)
    if then == "starts":
        now.recover()
        said = now.recovered["message"].splitlines()[-1].removeprefix("also: ")
        assert fresh(m, http).recover() is None
    else:
        said = snapshots.roll_back(without, now).splitlines()[-1]
    kept, = beside(m)
    assert kept.name.startswith("server.restoring-") and said == f"{LOOK}{kept}: look there before you delete it"
    assert world(kept / "server") == REAL and world(m.server_dir) == NEW
    backup.restore(without, m.server_dir)  # (and it's still there after the next one)
    assert world(kept / "server") == REAL and world(m.server_dir) == NEW and beside(m) == [kept]


@pytest.mark.parametrize("then", ["starts", "a restore"])
def test_with_no_server_folder(server, http, monkeypatch, then):
    """Renamed or deleted by hand meanwhile: that's not "all put back", and a backup with a world of its own doesn't replace it unseen."""
    m, without = server
    whole = backup.create(m.server_dir, m.config.backups.dir, "whole", [])
    snapshots.record(whole, m)
    cut_off(m, without, monkeypatch)
    m.server_dir.rename(m.server_dir.with_name("elsewhere"))
    now = fresh(m, http)
    if then == "starts":
        said = now.recover()
        assert backup.PUT_BACK not in now.recovered["message"]
    else:
        said = snapshots.roll_back(whole, now).splitlines()[-1]
    kept, = beside(m)
    assert said == f"{LOOK}{kept}: look there before you delete it" and world(kept / "server") == REAL


@pytest.mark.parametrize("note", [b"", b"\0" * 9, b'["wor', b'{"a": 1}'], ids=["empty", "zeros", "half", "no list"])
@pytest.mark.parametrize("then", ["starts", "a restore", "an update that fails"])
def test_a_damaged_note(server, http, modrinth, monkeypatch, note, then):
    """0.31.4's note of what it had moved, when the power went: nobody gets stuck, the world goes back, and nothing is deleted unseen."""
    m, without = server
    staging = cut_off(m, without, monkeypatch)
    (staging / backup.KEPT).write_bytes(note)
    put(staging / "server", {"config/a.toml": b"which of the two?"})
    put(m.server_dir, {"config/a.toml": b"here"})
    now = fresh(m, http)
    if then == "a restore":
        said = snapshots.roll_back(without, now)
    elif then == "starts":
        now.recover()
        said = now.recovered["message"]
        assert fresh(m, http).recover() is None
    else:
        modrinth.version("AAA", "2.0", ["1.21.1"], filename="crash-AAA-2.0.jar")
        result = update(now)
        assert "rolled back" in result.text and "failed too" not in result.text
        said = now.recovered["message"]
    kept, = beside(m)
    assert f"{LOOK}{kept}: look there" in said and (kept / "server/config/a.toml").read_bytes() == b"which of the two?"
    assert world(m.server_dir) == REAL


def test_with_a_file_where_its_folder_was(server, http, monkeypatch):
    m, without = server
    put(m.server_dir.with_name("server.restoring"), {backup.KEPT: b'["maps/web", "world"]', "server/maps/web/a.png": b"mine"})
    put(m.server_dir, {"maps": b"a file"})
    now = fresh(m, http)
    now.recover()
    kept, = beside(m)
    assert f"{LOOK}{kept}: look there" in now.recovered["message"] and (kept / "server/maps/web/a.png").read_bytes() == b"mine"


def test_a_damaged_note_with_nothing_left(server, http, monkeypatch):
    """Cut off after the folders were swapped: there's nothing of the server's in it."""
    m, without = server
    put(m.server_dir.with_name("server.restoring"), {backup.KEPT: b""})
    assert fresh(m, http).recover() == backup.PUT_BACK
    assert not beside(m) and fresh(m, http).recover() is None  # (the next start said that a roll back was stopped, #806)


def test_a_note_that_cant_be_read_now(server, http, monkeypatch):
    m, without = server
    staging = cut_off(m, without, monkeypatch)
    with monkeypatch.context() as mp:
        mp.setattr(backup.private, "read_json", lambda path: (_ for _ in ()).throw(PermissionError(13, "in use", str(path))))
        with pytest.raises(UpgradeError, match="couldn't be put back"):
            fresh(m, http).recover()
    assert world(staging / "server") == REAL
    assert fresh(m, http).recover() == backup.PUT_BACK and world(m.server_dir) == REAL
