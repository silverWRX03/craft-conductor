"""A modpack's update on a server that's off because it wouldn't run (#676): it's started with the new version, as after any
other update that's asked for (#660). One that someone stopped, or whose hours are over, stays off."""
import datetime
import threading
import time
from types import SimpleNamespace

import pytest

from craft_conductor import config as configmod, daemon, packupdate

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


NOON = datetime.datetime(2026, 12, 22, 12, 0)


def hours_over(s, monkeypatch, idle: bool = True) -> None:
    """The server's hours have just ended (at ``NOON``; not by this computer's clock)."""
    monkeypatch.setattr(s.d, "_run_schedules", lambda idle: None)
    s.d.m.config.schedule.hours_on, s.d.m.config.schedule.hours, s.d._hours_was_on = True, ["tue 10:00-12:00"], True
    daemon.set_current_server("alpha")  # (as the server's own loop: what it says is in its Activity)
    s.d._run_hours(NOON, idle)
    daemon.set_current_server(None)


@pytest.mark.parametrize("off, runs", [("gave up", True), ("a start that failed", True), ("gave up, Stop", False), ("gave up, hours over", False),
                                       ("a start that failed, hours over", False), ("Stop", False)])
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
        hours_over(s, monkeypatch)
    s.blame()  # (the new version puts it right)
    now = update(s)
    assert now["last_job"]["ok"] and s.updated(), now["last_job"]
    assert (": its files" in now["last_job"]["message"]) == (s.only_files and not runs), now["last_job"]
    assert now["state"] == ("running" if runs else "stopped") and s.d.want_running is runs and not s.d.gave_up, now
    # (a crash's stays unless its mod is gone, a failed start's until one works)
    assert (now["problem"] is None) == (off in ("a start that failed", "Stop")), now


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


@pytest.mark.parametrize("off", ["gave up", "Stop"])
@pytest.mark.parametrize("why", ["stage", "mod_problems", "_no_room_for_backup"], ids=["a download failed", "the mods don't fit together", "no room"])
def test_one_that_is_refused_changes_nothing(pack, monkeypatch, off, why):
    """Before any file was touched. The next one that works starts the server that gave up, and leaves the one that was stopped off."""
    s = pack
    if off == "Stop":
        assert s.start()["state"] == "running"
        s.d.stop_server()
    else:
        crash(s, monkeypatch)
    before, there = (s.d.want_running, s.d.gave_up, s.d.problem, s.d.proc), s.before()
    goes_in = s.only_files and off == "Stop"  # (none of these has a part in it)
    with monkeypatch.context() as mp:
        def refuse(*a):
            if why == "stage":
                raise OSError("timed out")
            return [SimpleNamespace(text="A Mod needs B Mod")] if why == "mod_problems" else "there isn't room for the backup before it"
        mp.setattr(s.d.m, why, refuse)
        now = update(s)
    assert now["last_job"]["ok"] == goes_in and s.before() == (there and not goes_in), now["last_job"]
    assert (s.d.want_running, s.d.gave_up, s.d.problem, s.d.proc) == before and now["state"] == "stopped"
    s.blame()
    now = update(s)
    assert now["state"] == ("running" if off == "gave up" else "stopped") and s.updated(), now["last_job"]


@pytest.mark.parametrize("keep", [None, "stop", NOON.timestamp() + 3600], ids=["", "until I stop it", "an hour more"])
def test_a_restart_that_waits_when_the_hours_end(pack, monkeypatch, keep):
    """It crashed just before: it stays off as one that ran is stopped, and nothing goes on saying that it restarts. Unless it's kept on."""
    s, crashed = pack, threading.Event()
    assert s.start()["state"] == "running"
    s.d.keep_on, wait = keep, s.d.stop_requested.wait
    monkeypatch.setattr(s.d.stop_requested, "wait", lambda t=None: crashed.wait(30) if t == 5 else wait(t))
    s.d.proc.proc.kill()
    s.d.proc.proc.stdin.close()
    wait_for(lambda: (s.d.job or {}).get("name") == "restart after crash")
    hours_over(s, monkeypatch, idle=False)
    s.d.last_job = None
    crashed.set()
    wait_for(lambda: s.d.last_job is not None and s.d.job is None, timeout=60)
    now = s.c.get("/api/servers/alpha/status")[1]
    assert now["state"] == ("running" if keep else "stopped") and s.d.want_running is bool(keep) and s.d.last_job["ok"], now
    if not keep:
        said = [e["message"] for e in s.d.events.since(0, 400)[0]]
        assert "server hours are over" in said[-1] and "restarting" in "".join(said[:-1]), said[-3:]
        now = update(s)
        assert now["last_job"]["ok"] and s.updated() and now["state"] == "stopped" and not s.d.want_running, now["last_job"]


@pytest.mark.parametrize("ends", ["it runs", "it fails"])
def test_a_start_under_way_when_the_hours_end(pack, monkeypatch, ends):
    """It goes on, and then the server is stopped as one that ran; when it fails, no update starts it later."""
    s, there, go_on, real = pack, threading.Event(), threading.Event(), pack.d._before_start
    s.d.stop_server()
    monkeypatch.setattr(s.d, "_before_start", lambda: (there.set(), go_on.wait(30), real())[2])
    if ends == "it fails":
        s.blame(f"badmod-1.0.jar|{BUG}")
    s.d.last_job = None
    assert s.c.post("/api/servers/alpha/server/start")[0] == 200 and there.wait(30)
    hours_over(s, monkeypatch, idle=False)
    go_on.set()
    wait_for(lambda: s.d.last_job is not None and s.d.job is None, timeout=60)
    assert s.d.last_job["ok"] is (ends == "it runs"), s.d.last_job
    s.d._run_hours(NOON + datetime.timedelta(minutes=1), True)
    wait_for(lambda: s.d.job is None and not s.d.want_running, timeout=60)
    s.blame()
    now = update(s)
    assert now["last_job"]["ok"] and s.updated() and now["state"] == "stopped" and not s.d.want_running, now["last_job"]


def test_what_waits_for_the_next_start_is_still_said(pack):
    """The server ran out of memory and got more, "from its next start": a version with only its own files doesn't start it again."""
    s = pack
    assert s.start()["state"] == "running"
    first = s.d.proc
    s.d.problem = {"title": "The server ran out of memory", "words": "x", "kind": "crash", "cause": "memory", "evidence": "", "time": time.time(),
                   "note": "", "actions": [], "fixed": "The server gets 6 GB from its next start"}
    now = update(s)
    assert now["last_job"]["ok"] and now["state"] == "running" and (s.d.proc is first) == s.only_files, now["last_job"]
    assert (now["problem"] is not None) == s.only_files, now["problem"]
