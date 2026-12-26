"""A modpack's update on a server that's off because it wouldn't run (#676): it's started with the new version, as after any
other update that's asked for (#660). One that someone stopped, or whose hours are over, stays off."""
import datetime

import pytest

from craft_conductor import config as configmod, packupdate

from test_pack_update import PROJECT, build, publish, sha1
from test_removed_mods import BLAMED, BUG, give_up, server  # noqa: F401 (a fixture)
from test_web import wait_for


@pytest.fixture(params=["its mods too", "only its own files"])
def pack(request, server, http, modrinth):  # noqa: F811
    """The server is made from a pack with a newer version, that brings a mod or only another config."""
    s, m = server, server.d.m
    # On the pack's Fabric, as setup does, and no update of its other mods that would come along.
    configmod.set_value(m.config.path, "server", "loader_version", '"0.16.0"')
    m.reload_config()
    assert m.apply(m.check()[0].plan).ok and m.check()[1].empty
    (m.server_dir / "fake_server.py").write_text(BLAMED)
    config = m.server_dir / "config" / "a.txt"
    config.parent.mkdir(exist_ok=True)
    config.write_text("one")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [], {"overrides/config/a.txt": "one"})
    mods = [build(http, modrinth, "PMODAAAA", "PV000001", "A Mod")] if request.param == "its mods too" else []
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", mods, {"overrides/config/a.txt": "two"})
    packupdate.record(m.config.root, "modrinth", PROJECT, "PACKV001", "Test Pack 1.0", {}, [], {}, {"config/a.txt": sha1(b"one")})
    m.reload_config()
    s.only_files = not mods
    s.updated = lambda: (config.read_text(), m.config.modpack.version, "AMod-PV000001.jar" in s.jars()) == ("two", "PACKV002", bool(mods))
    s.before = lambda: (config.read_text(), m.config.modpack.version, "AMod-PV000001.jar" in s.jars()) == ("one", "PACKV001", False)
    return s


def crash(s, monkeypatch) -> dict:
    """``give_up``, and what's under the stand-in's java.bat ends too: it would hold the server folder on Windows."""
    started, real = [], s.d.m.on_process
    monkeypatch.setattr(s.d.m, "on_process", lambda proc: (started.append(proc.proc), real(proc))[1])
    now = give_up(s, monkeypatch)
    for proc in started:
        proc.stdin.close()
    return now


def update(s) -> dict:
    """Press Update the pack; the status once it's done."""
    s.d.last_job = None
    assert s.c.post("/api/servers/alpha/modpack/update", {"version": "PACKV002"})[0] == 200
    wait_for(lambda: s.d.last_job is not None and s.d.job is None, timeout=60)
    return s.c.get("/api/servers/alpha/status")[1]


@pytest.mark.parametrize("off, runs", [("gave up", True), ("a start that failed", True), ("gave up, Stop", False), ("gave up, hours over", False),
                                       ("Stop", False)])
def test_it_starts_a_server_that_would_not_run(pack, monkeypatch, off, runs):
    s = pack
    if "gave up" in off:
        now = crash(s, monkeypatch)
        assert now["state"] == "stopped" and s.d.gave_up and now["problem"]["title"] == "Bad Mod stopped the server", now
    elif "failed" in off:
        s.blame(f"badmod-1.0.jar|{BUG}")
        assert s.start()["problem"]["title"] == "Bad Mod stopped the server"
    if "Stop" in off:
        s.d.stop_server()
    if "hours" in off:
        monkeypatch.setattr(s.d, "_run_schedules", lambda idle: None)  # (by this computer's clock)
        s.d.m.config.schedule.hours_on, s.d.m.config.schedule.hours, s.d._hours_was_on = True, ["tue 10:00-11:00"], True
        s.d._run_hours(datetime.datetime(2026, 12, 22, 12, 0), True)
    s.blame()  # (the new version puts it right)
    now = update(s)
    assert now["last_job"]["ok"] and s.updated(), now["last_job"]
    assert (": its files" in now["last_job"]["message"]) == (s.only_files and not runs), now["last_job"]
    assert now["state"] == ("running" if runs else "stopped") and s.d.want_running is runs and not s.d.gave_up, now
    assert (now["problem"] is None) == ("gave up" not in off), now  # (a crash's stays, unless its mod is gone)


@pytest.mark.parametrize("then, runs", [("", True), ("Stop", False)])
def test_the_mod_that_was_removed_goes_with_it(pack, monkeypatch, then, runs):
    """Remove was pressed on the Dashboard: that card goes too, once the mod is off."""
    s = pack
    s.press_remove(crash(s, monkeypatch)["problem"], "Bad Mod")
    if then:
        s.d.stop_server()
    now = update(s)
    assert now["last_job"]["ok"] and s.updated() and "badmod-1.0.jar" not in s.jars(), now["last_job"]
    assert now["state"] == ("running" if runs else "stopped") and now["problem"] is None, now


def test_one_that_does_not_run_either_is_undone(pack, monkeypatch):
    """The server is off then, as before, and a Start or the next try is as after giving up."""
    s = pack
    crash(s, monkeypatch)
    now = update(s)
    assert not now["last_job"]["ok"] and "rolled back" in now["last_job"]["message"] and s.before(), now["last_job"]
    assert now["state"] == "stopped" and s.d.gave_up and now["problem"], now
    s.blame()
    assert update(s)["state"] == "running" and s.updated()
