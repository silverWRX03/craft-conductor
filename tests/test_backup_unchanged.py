"""A server that stays off needs no backup by the clock: each would be the last one again, and push an older one out (#797)."""

import logging
import os
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from craft_conductor import areas, backup, config as configmod
from craft_conductor.daemon import Daemon

from flowkit import LEVEL_DAT
from test_manager import manager, update
from test_web import wait_for


@pytest.fixture
def server(make_config, http):
    """A server that's off, with a world; ``due()``: its scheduled backup comes due. How many backups there are then."""
    m = manager(make_config(), http, ["1.21.1"])
    assert update(m).ok
    world = m.server_dir / "world"
    (world / "region").mkdir(parents=True, exist_ok=True)
    (world / "level.dat").write_bytes(LEVEL_DAT)
    (world / "region" / "r.0.0.mca").write_bytes(b"\0" * 8192)
    return opened(m)


def opened(m) -> SimpleNamespace:
    m.config.schedule.backup = "* * * * *"
    d = Daemon(m, autostart=False)
    d.proc = None

    def due() -> int:
        d.last_job, d._sched_last = None, datetime.now() - timedelta(minutes=2)
        d._run_schedules()
        wait_for(lambda: d.job is None and d.last_job, timeout=60)
        assert d.last_job["name"] == "scheduled backup" and d.last_job["ok"], d.last_job
        return len(made(m))
    return SimpleNamespace(m=m, d=d, due=due, world=m.server_dir / "world")


def made(m) -> list:
    return [p for p in backup.list_backups(m.config.backups.dir) if "-scheduled" in p.name]


def test_a_server_that_stays_off_gets_one_backup_by_the_clock(server, caplog):
    caplog.set_level(logging.INFO)
    assert [server.due() for _ in range(3)] == [1, 1, 1]
    said = [x for x in caplog.messages if x.startswith("scheduled backup skipped")]
    assert said == [f"scheduled backup skipped: the server is off, and nothing has changed since {made(server.m)[0].name}"]  # (said once)
    (server.m.server_dir / "logs").mkdir(exist_ok=True)
    (server.m.server_dir / "logs" / "latest.log").write_text("not in a backup")
    assert opened(server.m).due() == 1  # (Craft Conductor was closed in between)


def old(path, text: bytes):
    path.write_bytes(text)
    os.utime(path, (1_600_000_000, 1_600_000_000))


@pytest.mark.parametrize("change", [
    lambda s: old(s.world / "level.dat", LEVEL_DAT),
    lambda s: old(s.world / "added.dat", b"put there by hand, with its old date"),
    lambda s: (s.world / "region" / "r.0.0.mca").unlink(),
    lambda s: configmod.set_value(s.m.config.path, "backups", "keep", "7"),
    lambda s: made(s.m)[-1].unlink()], ids=["played or edited", "added", "deleted", "a setting", "the backup is gone"])
def test_what_changed_while_it_was_off_is_backed_up(server, change):
    assert server.due() == 1
    names = {(p.name, p.stat().st_mtime_ns) for p in made(server.m)}
    change(server)
    server.due()
    assert {(p.name, p.stat().st_mtime_ns) for p in made(server.m)} - names, "no new backup"


@pytest.mark.parametrize("how", ["cut off", "zeros", "empty", "found damaged"])
def test_a_last_backup_that_got_damaged_doesnt_count(server, how):
    """Its disk is going bad, or the backups folder was moved half: the next one by the clock is a good one."""
    assert server.due() == 1
    archive, folder = made(server.m)[0], server.m.config.backups.dir
    data, st = archive.read_bytes(), archive.stat()
    if how == "found damaged":  # (as big and old as it was: only Check can tell)
        archive.write_bytes(b"\0" * len(data))
        os.utime(archive, ns=(st.st_atime_ns, st.st_mtime_ns))
        assert not areas.check(folder, archive.name)["ok"]
    else:
        archive.write_bytes({"cut off": data[:len(data) // 2], "zeros": b"\0" * len(data), "empty": b""}[how])
    assert [server.due(), server.due()] == [2, 2]
    assert areas.verify(made(server.m)[-1])["ok"]


@pytest.mark.parametrize("text", ["", "{", "[]", '{"backup": 1}', "[" * 100_000], ids=["empty", "cut off", "a list", "half", "nested"])
def test_a_damaged_note_asks_for_a_backup(server, text):
    assert server.due() == 1
    (server.m.config.state_dir / "last-backup.json").write_text(text)
    assert [server.due(), server.due()] == [2, 2]


def test_a_server_that_runs_is_backed_up_every_time(server):
    server.d.proc = SimpleNamespace(running=True, pause_saving=lambda: None, resume_saving=lambda: None)
    assert [server.due(), server.due()] == [1, 2]
    server.d.proc = None
    assert [server.due(), server.due()] == [3, 3]  # (what it saved as it stopped)


def test_a_copy_that_couldnt_be_made_is_made_later(server, tmp_path):
    """The drive wasn't plugged in: its copy is made once it is, of the backup there is."""
    usb, told = tmp_path / "usb", []
    server.m.config.backups.copy_to = usb
    server.m.notifier.send = lambda text, *a, **k: told.append(text)
    assert [server.due(), server.due()] == [1, 1] and len(told) == 1  # (said once)
    usb.mkdir()
    assert [server.due(), server.due()] == [1, 1]
    assert [p.name for p in usb.rglob("*.tar.gz")] == [made(server.m)[0].name]
    next(usb.rglob("*.tar.gz")).unlink()
    assert server.due() == 1 and not list(usb.rglob("*.tar.gz"))  # (deleted there by hand: it was copied)


@pytest.mark.parametrize("state, own, again", [
    ("failed", True, True), ("done", True, False), ("waiting", False, False), (None, True, False), (None, False, True)])
def test_a_copy_to_the_cloud_that_failed_is_tried_again(server, state, own, again):
    """``own``: it's on the list of the copies this server made there. (No state: Craft Conductor was opened since.)"""
    queued, root = [], server.m.config.root
    server.m.config.backups.cloud = True
    assert server.due() == 1
    name = made(server.m)[0].name
    backup.start_copies_made(root)
    if own:
        backup.note_copy(root, "cloud", name, [])
    server.d.hub = SimpleNamespace(cloud=SimpleNamespace(
        statuses=lambda r: {name: {"state": state}} if state else {}, queue=lambda r, archive, keep: queued.append(archive.name)))
    assert server.due() == 1 and queued == [name] * again
