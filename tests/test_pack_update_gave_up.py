"""A modpack's update on a server that's off because it wouldn't run (#676): it's started with the new version, as after any
other update that's asked for (#660). One that someone stopped, or whose hours are over, stays off."""
import datetime
import time
from types import SimpleNamespace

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


def hours(s, over: bool, keep=None) -> None:
    """The server has hours that are on now, or over (whatever this computer's clock says)."""
    days = [("mon", "tue", "wed", "thu", "fri", "sat", "sun")[(datetime.date.today().weekday() + x) % 7] for x in ((3,) if over else (0, 1))]
    r = s.c.post("/api/servers/alpha/settings", {"hours_on": True, "hours": [f"{day} 00:00-24:00" for day in days]})
    assert r[0] == 200 and s.d.hours_info()["active"] and s.d.hours_info()["on"] is not over, r
    s.d.keep_on = keep


@pytest.mark.parametrize("off, runs", [("gave up", True), ("gave up, Stop", False), ("Stop", False), ("gave up in its hours", True),
                                       ("gave up, hours over", False), ("gave up, hours over, an hour more", True),
                                       ("gave up, hours over, until I stop it", True)])
def test_it_starts_a_server_that_would_not_run(pack, monkeypatch, off, runs):
    s = pack
    monkeypatch.setattr(s.d, "_run_schedules", lambda idle: None)  # (the update itself asks for the hours)
    if "gave up" in off:
        now = crash(s, monkeypatch)
        assert now["state"] == "stopped" and s.d.gave_up and now["problem"]["title"] == "Bad Mod stopped the server", now
    if "Stop" in off:
        s.d.stop_server()
    if "hours" in off:
        hours(s, "over" in off, time.time() + 3600 if "more" in off else "stop" if "until" in off else None)
    s.blame()  # (the new version puts it right)
    now = update(s)
    assert now["last_job"]["ok"] and s.updated(), now["last_job"]
    assert (": its files" in now["last_job"]["message"]) == (s.only_files and not runs), now["last_job"]
    assert now["state"] == ("running" if runs else "stopped") and s.d.want_running is runs, now
    assert (now["problem"] is None) == (off == "Stop"), now  # (a crash's stays until it's dismissed, or its mod is gone)


def test_a_failed_starts_message_goes_once_it_runs(pack):
    """It's started with a version that changes mods; one with only its own files leaves it off, and the message there."""
    s = pack
    s.blame(f"badmod-1.0.jar|{BUG}")
    assert s.start()["problem"]["title"] == "Bad Mod stopped the server"
    s.blame()
    now = update(s)
    assert now["last_job"]["ok"] and s.updated(), now["last_job"]
    assert now["state"] == ("stopped" if s.only_files else "running") and (now["problem"] is None) != s.only_files, now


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
            return [SimpleNamespace(text="A Mod needs B Mod", needs="bmod")] if why == "mod_problems" else "there isn't room for the backup before it"
        mp.setattr(s.d.m, why, refuse)
        now = update(s)
    assert now["last_job"]["ok"] == goes_in and s.before() == (there and not goes_in), now["last_job"]
    assert (s.d.want_running, s.d.gave_up, s.d.problem, s.d.proc) == before and now["state"] == "stopped"
    s.blame()
    now = update(s)
    assert now["state"] == ("running" if off == "gave up" else "stopped") and s.updated(), now["last_job"]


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


def test_a_mods_file_that_cant_be_downloaded(pack, http, monkeypatch):
    """The page has plain words, and the failure report the address and the cause (#790)."""
    from craft_conductor.http import HttpError
    if pack.only_files:
        pytest.skip("no mod to download")
    real, why = http.download, "request failed: <urlopen error [Errno 11001] getaddrinfo failed>"

    def download(url, *a, **k):
        if "PMODAAAA" in url:
            raise HttpError(url, None, why)
        return real(url, *a, **k)
    monkeypatch.setattr(http, "download", download)
    update(pack)
    message, _, report = pack.d.last_job["message"].partition("\nThe details are in ")
    assert not pack.d.last_job["ok"] and pack.before() and "couldn't reach " in message and "http" not in message, message
    with open(report, encoding="utf-8") as f:
        assert f"{why} (http" in f.read()
